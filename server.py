import csv
import base64
import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(os.environ.get("AFP_DB_PATH", DATA_DIR / "afp_cefs.sqlite3"))
AUTH_USER = os.environ.get("AFP_AUTH_USER", "admin")
AUTH_PASSWORD = os.environ.get("AFP_AUTH_PASSWORD", "")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def row_to_dict(row):
    return dict(row) if row is not None else None


def init_db():
    with get_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS militares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                bone TEXT,
                pelotao TEXT,
                comandante_pelotao TEXT,
                observacao TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_militares_nome ON militares(nome);
            CREATE INDEX IF NOT EXISTS idx_militares_bone ON militares(bone);
            CREATE INDEX IF NOT EXISTS idx_militares_pelotao ON militares(pelotao);

            CREATE TABLE IF NOT EXISTS atendimentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                militar_id INTEGER NOT NULL,
                inicio_atendimento TEXT NOT NULL,
                fim_atendimento TEXT,
                tempo_fora_minutos INTEGER,
                sintoma TEXT,
                foi_hospital INTEGER NOT NULL DEFAULT 0,
                hospital_nome TEXT,
                observacao TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (militar_id) REFERENCES militares(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_atendimentos_militar ON atendimentos(militar_id);
            CREATE INDEX IF NOT EXISTS idx_atendimentos_inicio ON atendimentos(inicio_atendimento);
            CREATE INDEX IF NOT EXISTS idx_atendimentos_fim ON atendimentos(fim_atendimento);
            """
        )
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(atendimentos)").fetchall()
        }
        if "hospital_nome" not in columns:
            db.execute("ALTER TABLE atendimentos ADD COLUMN hospital_nome TEXT")


def seed_from_csv_if_empty():
    seed_path = DATA_DIR / "militares_seed.csv"
    if not seed_path.exists():
        return
    with get_db() as db:
        count = db.execute("SELECT COUNT(*) AS total FROM militares").fetchone()["total"]
        if count:
            return
        with seed_path.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            for record in reader:
                nome = (record.get("nome") or "").strip()
                if not nome:
                    continue
                stamp = now_iso()
                db.execute(
                    """
                    INSERT INTO militares
                        (nome, bone, pelotao, comandante_pelotao, observacao, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nome,
                        (record.get("bone") or "").strip(),
                        (record.get("pelotao") or "").strip(),
                        (record.get("comandante_pelotao") or "").strip(),
                        (record.get("observacao") or "").strip(),
                        stamp,
                        stamp,
                    ),
                )


def read_body(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    if not length:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    return json.loads(raw or "{}")


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    return str(value).lower() in {"1", "true", "sim", "yes", "on"}


def minutes_between(start_iso, end_iso):
    start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    end = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
    return max(0, round((end - start).total_seconds() / 60))


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC_DIR), **kwargs)

    def is_authorized(self):
        if not AUTH_PASSWORD:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
            user, password = decoded.split(":", 1)
        except Exception:
            return False
        return hmac.compare_digest(user, AUTH_USER) and hmac.compare_digest(password, AUTH_PASSWORD)

    def require_auth(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="AFP CEFS Saúde"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Autenticação necessária.".encode("utf-8"))

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def send_json(self, payload, status=200):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def send_error_json(self, message, status=400):
        self.send_json({"error": message}, status)

    def do_GET(self):
        if not self.is_authorized():
            return self.require_auth()
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.handle_api_get(parsed)
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        if not self.is_authorized():
            return self.require_auth()
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.handle_api_post(parsed)
        return self.send_error_json("Rota não encontrada.", 404)

    def do_PUT(self):
        if not self.is_authorized():
            return self.require_auth()
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.handle_api_put(parsed)
        return self.send_error_json("Rota não encontrada.", 404)

    def do_DELETE(self):
        if not self.is_authorized():
            return self.require_auth()
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            return self.handle_api_delete(parsed)
        return self.send_error_json("Rota não encontrada.", 404)

    def handle_api_get(self, parsed):
        params = parse_qs(parsed.query)
        if parsed.path == "/api/health":
            return self.send_json({"ok": True})
        if parsed.path == "/api/militares":
            query = (params.get("q", [""])[0] or "").strip()
            with get_db() as db:
                if query:
                    like = f"%{query}%"
                    rows = db.execute(
                        """
                        SELECT * FROM militares
                        WHERE nome LIKE ? OR bone LIKE ? OR pelotao LIKE ?
                        ORDER BY nome COLLATE NOCASE
                        LIMIT 50
                        """,
                        (like, like, like),
                    ).fetchall()
                else:
                    rows = db.execute(
                        "SELECT * FROM militares ORDER BY nome COLLATE NOCASE LIMIT 300"
                    ).fetchall()
            return self.send_json([row_to_dict(row) for row in rows])
        if parsed.path.startswith("/api/militares/") and parsed.path.endswith("/historico"):
            militar_id = parsed.path.split("/")[3]
            with get_db() as db:
                militar = db.execute("SELECT * FROM militares WHERE id = ?", (militar_id,)).fetchone()
                rows = db.execute(
                    """
                    SELECT a.*, m.nome, m.bone, m.pelotao, m.comandante_pelotao
                    FROM atendimentos a
                    JOIN militares m ON m.id = a.militar_id
                    WHERE a.militar_id = ?
                    ORDER BY a.inicio_atendimento DESC
                    """,
                    (militar_id,),
                ).fetchall()
            if militar is None:
                return self.send_error_json("Militar não encontrado.", 404)
            return self.send_json(
                {"militar": row_to_dict(militar), "atendimentos": [row_to_dict(row) for row in rows]}
            )
        if parsed.path == "/api/atendimentos":
            return self.list_atendimentos(params)
        if parsed.path == "/api/resumo":
            return self.get_resumo()
        return self.send_error_json("Rota não encontrada.", 404)

    def handle_api_post(self, parsed):
        if parsed.path == "/api/militares":
            return self.save_militar(None)
        if parsed.path == "/api/atendimentos":
            body = read_body(self)
            militar_id = body.get("militar_id")
            if not militar_id:
                return self.send_error_json("Selecione um militar.")
            stamp = now_iso()
            with get_db() as db:
                militar = db.execute("SELECT id FROM militares WHERE id = ?", (militar_id,)).fetchone()
                if militar is None:
                    return self.send_error_json("Militar não encontrado.", 404)
                cursor = db.execute(
                    """
                    INSERT INTO atendimentos
                        (militar_id, inicio_atendimento, sintoma, foi_hospital, hospital_nome, observacao, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        militar_id,
                        body.get("inicio_atendimento") or stamp,
                        (body.get("sintoma") or "").strip(),
                        1 if parse_bool(body.get("foi_hospital", False)) else 0,
                        (body.get("hospital_nome") or "").strip(),
                        (body.get("observacao") or "").strip(),
                        stamp,
                        stamp,
                    ),
                )
                atendimento = self.fetch_atendimento(db, cursor.lastrowid)
            return self.send_json(row_to_dict(atendimento), 201)
        return self.send_error_json("Rota não encontrada.", 404)

    def handle_api_put(self, parsed):
        if parsed.path.startswith("/api/militares/"):
            militar_id = parsed.path.split("/")[3]
            return self.save_militar(militar_id)
        if parsed.path.startswith("/api/atendimentos/"):
            atendimento_id = parsed.path.split("/")[3]
            if parsed.path.endswith("/encerrar"):
                return self.close_atendimento(atendimento_id)
            return self.update_atendimento(atendimento_id)
        return self.send_error_json("Rota não encontrada.", 404)

    def handle_api_delete(self, parsed):
        if parsed.path.startswith("/api/atendimentos/"):
            atendimento_id = parsed.path.split("/")[3]
            with get_db() as db:
                existing = db.execute(
                    "SELECT id FROM atendimentos WHERE id = ?", (atendimento_id,)
                ).fetchone()
                if existing is None:
                    return self.send_error_json("Atendimento não encontrado.", 404)
                db.execute("DELETE FROM atendimentos WHERE id = ?", (atendimento_id,))
            return self.send_json({"ok": True})
        return self.send_error_json("Rota não encontrada.", 404)

    def save_militar(self, militar_id):
        body = read_body(self)
        nome = (body.get("nome") or "").strip()
        if not nome:
            return self.send_error_json("Informe o nome do militar.")
        stamp = now_iso()
        created = militar_id is None
        fields = (
            nome,
            (body.get("bone") or "").strip(),
            (body.get("pelotao") or "").strip(),
            (body.get("comandante_pelotao") or "").strip(),
            (body.get("observacao") or "").strip(),
            stamp,
        )
        with get_db() as db:
            if militar_id:
                db.execute(
                    """
                    UPDATE militares
                    SET nome = ?, bone = ?, pelotao = ?, comandante_pelotao = ?,
                        observacao = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (*fields, militar_id),
                )
            else:
                cursor = db.execute(
                    """
                    INSERT INTO militares
                        (nome, bone, pelotao, comandante_pelotao, observacao, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*fields[:-1], stamp, stamp),
                )
                militar_id = cursor.lastrowid
            row = db.execute("SELECT * FROM militares WHERE id = ?", (militar_id,)).fetchone()
        return self.send_json(row_to_dict(row), 201 if created else 200)

    def update_atendimento(self, atendimento_id):
        body = read_body(self)
        stamp = now_iso()
        with get_db() as db:
            existing = db.execute("SELECT * FROM atendimentos WHERE id = ?", (atendimento_id,)).fetchone()
            if existing is None:
                return self.send_error_json("Atendimento não encontrado.", 404)
            fim = body.get("fim_atendimento")
            inicio = body.get("inicio_atendimento") or existing["inicio_atendimento"]
            tempo = body.get("tempo_fora_minutos")
            if fim and tempo in (None, ""):
                tempo = minutes_between(inicio, fim)
            db.execute(
                """
                UPDATE atendimentos
                SET inicio_atendimento = ?, fim_atendimento = ?, tempo_fora_minutos = ?,
                    sintoma = ?, foi_hospital = ?, hospital_nome = ?, observacao = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    inicio,
                    fim or None,
                    tempo,
                    (body.get("sintoma") or "").strip(),
                    1 if parse_bool(body.get("foi_hospital", False)) else 0,
                    (body.get("hospital_nome") or "").strip(),
                    (body.get("observacao") or "").strip(),
                    stamp,
                    atendimento_id,
                ),
            )
            atendimento = self.fetch_atendimento(db, atendimento_id)
        return self.send_json(row_to_dict(atendimento))

    def close_atendimento(self, atendimento_id):
        body = read_body(self)
        fim = body.get("fim_atendimento") or now_iso()
        stamp = now_iso()
        with get_db() as db:
            existing = db.execute("SELECT * FROM atendimentos WHERE id = ?", (atendimento_id,)).fetchone()
            if existing is None:
                return self.send_error_json("Atendimento não encontrado.", 404)
            tempo = minutes_between(existing["inicio_atendimento"], fim)
            db.execute(
                """
                UPDATE atendimentos
                SET fim_atendimento = ?, tempo_fora_minutos = ?, sintoma = ?,
                    foi_hospital = ?, hospital_nome = ?, observacao = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    fim,
                    tempo,
                    (body.get("sintoma") or existing["sintoma"] or "").strip(),
                    1 if parse_bool(body.get("foi_hospital", existing["foi_hospital"])) else 0,
                    (body.get("hospital_nome") or existing["hospital_nome"] or "").strip(),
                    (body.get("observacao") or existing["observacao"] or "").strip(),
                    stamp,
                    atendimento_id,
                ),
            )
            atendimento = self.fetch_atendimento(db, atendimento_id)
        return self.send_json(row_to_dict(atendimento))

    def fetch_atendimento(self, db, atendimento_id):
        return db.execute(
            """
            SELECT a.*, m.nome, m.bone, m.pelotao, m.comandante_pelotao
            FROM atendimentos a
            JOIN militares m ON m.id = a.militar_id
            WHERE a.id = ?
            """,
            (atendimento_id,),
        ).fetchone()

    def list_atendimentos(self, params):
        where = []
        args = []
        q = (params.get("q", [""])[0] or "").strip()
        pelotao = (params.get("pelotao", [""])[0] or "").strip()
        status = (params.get("status", [""])[0] or "").strip()
        hospital = (params.get("hospital", [""])[0] or "").strip()
        data = (params.get("data", [""])[0] or "").strip()
        if q:
            like = f"%{q}%"
            where.append("(m.nome LIKE ? OR m.bone LIKE ?)")
            args.extend([like, like])
        if pelotao:
            where.append("m.pelotao LIKE ?")
            args.append(f"%{pelotao}%")
        if status == "aberto":
            where.append("a.fim_atendimento IS NULL")
        elif status == "encerrado":
            where.append("a.fim_atendimento IS NOT NULL")
        if hospital == "sim":
            where.append("a.foi_hospital = 1")
        elif hospital == "nao":
            where.append("a.foi_hospital = 0")
        if data:
            where.append("substr(a.inicio_atendimento, 1, 10) = ?")
            args.append(data)
        where_sql = "WHERE " + " AND ".join(where) if where else ""
        with get_db() as db:
            rows = db.execute(
                f"""
                SELECT a.*, m.nome, m.bone, m.pelotao, m.comandante_pelotao
                FROM atendimentos a
                JOIN militares m ON m.id = a.militar_id
                {where_sql}
                ORDER BY a.inicio_atendimento DESC
                LIMIT 500
                """,
                args,
            ).fetchall()
        return self.send_json([row_to_dict(row) for row in rows])

    def get_resumo(self):
        with get_db() as db:
            detalhes = db.execute(
                """
                SELECT a.*, m.nome, m.bone, m.pelotao, m.comandante_pelotao
                FROM atendimentos a
                JOIN militares m ON m.id = a.militar_id
                ORDER BY a.inicio_atendimento DESC
                LIMIT 30
                """
            ).fetchall()
            totals = db.execute(
                """
                SELECT
                    COUNT(*) AS atendimentos,
                    COUNT(DISTINCT militar_id) AS militares_atendidos,
                    SUM(CASE WHEN foi_hospital = 1 THEN 1 ELSE 0 END) AS hospital,
                    SUM(CASE WHEN fim_atendimento IS NULL THEN 1 ELSE 0 END) AS abertos
                FROM atendimentos
                """
            ).fetchone()
            por_pelotao = db.execute(
                """
                SELECT COALESCE(NULLIF(m.pelotao, ''), 'Sem pelotão') AS pelotao,
                       COUNT(*) AS atendimentos,
                       COUNT(DISTINCT a.militar_id) AS militares,
                       SUM(CASE WHEN a.foi_hospital = 1 THEN 1 ELSE 0 END) AS hospital
                FROM atendimentos a
                JOIN militares m ON m.id = a.militar_id
                GROUP BY COALESCE(NULLIF(m.pelotao, ''), 'Sem pelotão')
                ORDER BY pelotao
                """
            ).fetchall()
            abertos = db.execute(
                """
                SELECT a.*, m.nome, m.bone, m.pelotao
                FROM atendimentos a
                JOIN militares m ON m.id = a.militar_id
                WHERE a.fim_atendimento IS NULL
                ORDER BY a.inicio_atendimento
                """
            ).fetchall()
        payload = row_to_dict(totals) or {}
        payload["hospital"] = payload.get("hospital") or 0
        payload["abertos"] = payload.get("abertos") or 0
        payload["por_pelotao"] = [row_to_dict(row) for row in por_pelotao]
        payload["atendimentos_abertos"] = [row_to_dict(row) for row in abertos]
        payload["detalhes"] = [row_to_dict(row) for row in detalhes]
        return self.send_json(payload)


def main():
    init_db()
    seed_from_csv_if_empty()
    port = int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), AppHandler)
    print(f"AFP CEFS rodando em http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
