# Брехунець (news-digest)

Брехунець: особистий дайджест новин (AI, агенти й харнеси, робототехніка, квантові обчислення, технології, Україна)
двічі на день на сайті й summary в Telegram, плюс повний **append-only лог** усіх новин у Parquet для аналізу в DuckDB.

## Як це працює
Запланована задача Claude Code двічі на день (08:00 і 19:00 Europe/Kyiv) виконує runbook з `CLAUDE.md`:
збирає RSS (`config/sources.toml`) і вебпошук, відкидає вже бачене, групує, пише самарі, дописує лог,
рендерить випуск у `digests/YYYY/MM/DD-HHMM.md`, публікує його на сайті й надсилає summary в Telegram.

## Архітектура
Документація за Spec Driven Development: [`docs/`](docs/sdd-adoption.md), починай із [карти архітектури](docs/architecture-map.md).

## Дані
```
data/<table>/date=YYYY-MM-DD/<run_id>-N.parquet   # нічого не перезаписується
```
Таблиці: `runs`, `source_status`, `raw_fetches`, `items` (версіонована), `item_urls`, `item_events`,
`item_links`, `digests`, `digest_items`, `deliveries`, `item_images`, `embeddings`. Схема й view: `schema/tables.sql`.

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

## Випуск у GitHub Actions
Workflow `digest` проводить випуск без сесії Claude: збір, відбір на Sonnet, запис у `main`, Telegram, сайт
([`docs/features/digest-in-actions`](docs/features/digest-in-actions/spec.md)). Розклад вимкнено, доки не виконано крок 4.

1. На своєму комп'ютері: `claude setup-token`. Токен діє рік і витрачає ліміт підписки.
2. Репозиторій → Settings → Secrets and variables → Actions → Secrets: `CLAUDE_CODE_OAUTH_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
3. Actions → digest → Run workflow, залиш «Проба». Випуск з'явиться в підсумку запуску, нікуди не надсилаючись.
4. Щоб перемкнутися: постав на паузу задачу «News digest» у Claude і додай там само змінну (Variables) `DIGEST_IN_ACTIONS` = `true`.

Якщо впало надсилання, натисни Re-run failed jobs: прийде лише те, чого бракує. Іншу модель задає змінна `DIGEST_MODEL`.

## Сайт
Стрічка випусків на GitHub Pages ([`docs/features/site`](docs/features/site/spec.md)). Після кожного випуску workflow `site`
переносить лог у `main`, збирає сайт і публікує його. Сайт публічний; код, лог і профіль лишаються в приватному репозиторії.

1. Репозиторій → [Settings → Pages](https://github.com/peakodev/news-digest/settings/pages) → Build and deployment → Source: **GitHub Actions**. Для приватного репозиторію потрібен план GitHub Pro.
2. [Actions → site](https://github.com/peakodev/news-digest/actions/workflows/site.yml) → Run workflow. Адреса: `https://peakodev.github.io/news-digest/`.
3. Власний домен, за бажання: у DNS додай CNAME `news` → `peakodev.github.io`, у Settings → Pages впиши домен у Custom domain і ще раз запусти workflow.

Локально:
```bash
python scripts/export_site.py && cd site && npm ci && npm run dev
```

## Семантичний пошук
`pip install fastembed && python scripts/nd.py embed` рахує вектори (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
384 виміри) у таблицю `embeddings`; `search` тоді поєднує BM25 і косинусну близькість (RRF).
