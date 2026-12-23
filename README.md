# news-digest

Особистий дайджест новин (AI, агенти й харнеси, робототехніка, квантові обчислення, технології, Україна)
тричі на день у Telegram, плюс повний **append-only лог** усіх новин у Parquet для аналізу в DuckDB.

## Як це працює
Запланована задача Claude Code тричі на день (08:00, 13:00, 19:00 Europe/Kyiv) виконує runbook з `CLAUDE.md`:
збирає RSS (`config/sources.toml`) і вебпошук, відкидає вже бачене, групує, пише самарі, дописує лог,
рендерить випуск у `digests/YYYY/MM/DD-HHMM.md` і надсилає його в Telegram.

## Архітектура
Документація за Spec Driven Development: [`docs/`](docs/sdd-adoption.md), починай із [карти архітектури](docs/architecture-map.md).

## Дані
```
data/<table>/date=YYYY-MM-DD/<run_id>-N.parquet   # нічого не перезаписується
```
Таблиці: `runs`, `source_status`, `raw_fetches`, `items` (версіонована), `item_urls`, `item_events`,
`item_links`, `digests`, `digest_items`, `deliveries`, `embeddings`. Схема й view: `schema/tables.sql`.

## Пограти з даними локально
```bash
pip install -r requirements.txt
python scripts/nd.py status
python scripts/nd.py search "humanoid"
python scripts/nd.py sql "SELECT first_seen_at::DATE d, rubric, count(*) FROM current_items GROUP BY ALL ORDER BY d DESC"
python scripts/nd.py export-db news.duckdb && duckdb -ui news.duckdb
```
Або напряму, без скрипта:
```sql
SELECT * FROM read_parquet('data/items/**/*.parquet', union_by_name = true);
```

## Семантичний пошук
`pip install fastembed && python scripts/nd.py embed` рахує вектори (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
384 виміри) у таблицю `embeddings`; `search` тоді поєднує BM25 і косинусну близькість (RRF).
