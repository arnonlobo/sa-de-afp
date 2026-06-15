import csv
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "militares_seed.csv"


def extract_text(pdf_path):
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        pass

    try:
        import fitz

        doc = fitz.open(str(pdf_path))
        return "\n".join(page.get_text("text") for page in doc)
    except Exception:
        pass

    try:
        from PyPDF2 import PdfReader

        reader = PdfReader(str(pdf_path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        return ""


def clean_spaces(value):
    return re.sub(r"\s+", " ", value or "").strip()


def split_full_name_and_war_name(value):
    tokens = clean_spaces(value).split()
    best = None
    for size in range(1, min(5, len(tokens) - 1) + 1):
        suffix = tokens[-size:]
        prefix = tokens[:-size]
        normalized_prefix = {re.sub(r"[^A-ZÁÉÍÓÚÂÊÔÃÕÇ]", "", item.upper()) for item in prefix}
        normalized_suffix = [re.sub(r"[^A-ZÁÉÍÓÚÂÊÔÃÕÇ]", "", item.upper()) for item in suffix]
        if all(item and item in normalized_prefix for item in normalized_suffix):
            best = size
    if not best:
        return clean_spaces(value), ""
    return clean_spaces(" ".join(tokens[:-best])), clean_spaces(" ".join(tokens[-best:]))


def normalize_ord(value):
    value = value.replace("ª", "").replace("º", "")
    try:
        return int(value)
    except ValueError:
        return None


def parse_commanders(text):
    commanders = {}
    current_cia = None
    for raw_line in text.splitlines():
        line = clean_spaces(raw_line)
        if not line:
            continue
        match_cia = re.search(r"CMT DA\s+(\d+)\s*CIA$", line, re.I)
        match_pel = re.search(r"CMT DO\s+(\d+)\s*PEL$", line, re.I)
        if match_cia:
            current_cia = normalize_ord(match_cia.group(1))
            continue
        if match_pel and current_cia:
            pel = normalize_ord(match_pel.group(1))
            before_function = re.split(r"\s+CMT\s+", line, maxsplit=1, flags=re.I)[0]
            after_grade = re.split(r"\s+CAD\s+PM\s+", before_function, maxsplit=1, flags=re.I)
            if len(after_grade) != 2:
                continue
            name_block = after_grade[1]
            last_cad = name_block.rfind(" CAD ")
            if last_cad != -1:
                commander = clean_spaces(name_block[last_cad + 1 :])
            else:
                tokens = name_block.split()
                commander = clean_spaces(" ".join(tokens[-2:]))
            commanders[(current_cia, pel)] = commander
    return commanders


def parse_cartilha_records(text, commanders=None):
    commanders = commanders or {}
    records = []
    current_cia = None
    current_pel = None
    current_cia_name = ""
    current_pel_name = ""
    for raw_line in text.splitlines():
        line = clean_spaces(raw_line)
        if not line:
            continue
        upper = line.upper()
        cia_match = re.match(r"^(\d+)[ªº]?\s+COMPANHIA\s+[–—-]\s+(.+)$", line, re.I)
        pel_match = re.match(r"^(\d+)[ªº]?\s+PELOTÃO\s+[–—-]\s+(.+)$", line, re.I)
        if cia_match:
            current_cia = normalize_ord(cia_match.group(1))
            current_cia_name = clean_spaces(cia_match.group(2))
            continue
        if pel_match:
            current_pel = normalize_ord(pel_match.group(1))
            current_pel_name = clean_spaces(pel_match.group(2))
            continue

        row = re.match(r"^(?P<bone>\d{2,4})\s+(?P<pm>\d{7})\s+AL\s+SGT\s+(?P<nome>.+)$", line, re.I)
        if row and current_cia and current_pel:
            pelotao = f"{current_cia}ª CIA - {current_pel}º PEL"
            if current_pel_name:
                pelotao = f"{pelotao} - {current_pel_name}"
            comandante = commanders.get((current_cia, current_pel), "")
            nome, nome_guerra = split_full_name_and_war_name(row.group("nome"))
            observacao = f"Nº PM: {clean_spaces(row.group('pm'))}; Cia: {current_cia_name}"
            if nome_guerra:
                observacao = f"{observacao}; Nome de guerra: {nome_guerra}"
            records.append(
                {
                    "nome": nome,
                    "bone": clean_spaces(row.group("bone")).zfill(4),
                    "pelotao": pelotao,
                    "comandante_pelotao": comandante,
                    "observacao": observacao,
                }
            )
    return records


def main(paths):
    if not paths:
        print("Uso: python scripts/import_pdfs.py arquivo1.pdf arquivo2.pdf", file=sys.stderr)
        return 2
    extracted = {}
    for item in paths:
        pdf = Path(item)
        text = extract_text(pdf)
        if not text:
            print(f"Não foi possível extrair texto de {pdf}. Instale pdftotext ou exporte CSV manualmente.", file=sys.stderr)
            continue
        extracted[pdf.name] = text
    combined = "\n".join(extracted.values())
    commanders = parse_commanders(combined)
    all_records = []
    for text in extracted.values():
        all_records.extend(parse_cartilha_records(text, commanders))
    seen = set()
    unique = []
    for record in all_records:
        key = (record["bone"], record["nome"].upper())
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["nome", "bone", "pelotao", "comandante_pelotao", "observacao"],
        )
        writer.writeheader()
        writer.writerows(unique)
    print(f"{len(unique)} registro(s) gravado(s) em {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
