# AFP CEFS Saúde

PWA para controlar atendimentos médicos durante a atividade física programada do CEFS.

## Rodar

```powershell
python server.py
```

Abra `http://127.0.0.1:3000` no navegador. No celular, use o IP do computador na mesma rede ou suba o projeto para a VPS.

## Importar militares

O sistema inicializa o banco SQLite a partir de `data/militares_seed.csv` quando o banco ainda está vazio.

Para tentar extrair dados dos PDFs:

```powershell
python scripts/import_pdfs.py "C:\Users\arnon\Downloads\Cartilha AFP CEFS 2026.pdf" "C:\Users\arnon\Downloads\ESCALA_AMBIENTACAO_AFP_CEFS_15-06_-2026  2.pdf"
```

Depois revise `data/militares_seed.csv` antes de usar. Se o banco já existir, apague apenas `data/afp_cefs.sqlite3` para recriar a partir do CSV revisado.

## Dados

- Banco: `data/afp_cefs.sqlite3`
- Cadastro: nome, boné, pelotão, comandante do pelotão e observação.
- Atendimento: início, fim, tempo fora, sintoma, hospital e observação.
