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

## Випуск у GitHub Actions
Workflow `digest` проводить випуск без сесії Claude: збір, відбір на Sonnet, запис у `main`, Telegram, сайт
([`docs/features/digest-in-actions`](docs/features/digest-in-actions/spec.md)). Розклад вимкнено, доки не виконано крок 4.

1. На своєму комп'ютері: `claude setup-token`. Токен діє рік і витрачає ліміт підписки.
2. Репозиторій → Settings → Secrets and variables → Actions → Secrets: `CLAUDE_CODE_OAUTH_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
3. Actions → digest → Run workflow, залиш «Проба». Випуск з'явиться в підсумку запуску, нікуди не надсилаючись.
4. Щоб перемкнутися: постав на паузу задачу «News digest» у Claude і додай там само змінну (Variables) `DIGEST_IN_ACTIONS` = `true`.

Якщо впало надсилання, натисни Re-run failed jobs: прийде лише те, чого бракує. Іншу модель задає змінна `DIGEST_MODEL`.

## Сайт
Приватна стрічка випусків ([`docs/features/site`](docs/features/site/spec.md)). Після кожного випуску workflow `site`
переносить лог у `main`, збирає сайт і викладає його в Cloudflare. Без захисту Cloudflare Access новини не публікуються.

Налаштувати один раз, саме в такому порядку:
0. Власний домен, якщо потрібен: у [Cloudflare](https://dash.cloudflare.com) Domains → Onboard a domain → безкоштовний план.
   Звір перелік DNS-записів зі старим сервером імен, вимкни DNSSEC, якщо він увімкнений, і в реєстратора заміни сервери імен
   на ті, що дав Cloudflare. Переносити треба весь домен: окремий піддомен дозволено лише на Enterprise. Дочекайся статусу Active.
1. [Cloudflare](https://dash.cloudflare.com): відкрий Workers & Pages (так з'явиться адреса `*.workers.dev`) і Zero Trust (обери назву команди, безкоштовний план).
2. GitHub → Settings → Developer settings → [OAuth Apps](https://github.com/settings/developers) → New OAuth app.
   Homepage: `https://<команда>.cloudflareaccess.com`, callback: `https://<команда>.cloudflareaccess.com/cdn-cgi/access/callback`.
3. Zero Trust → Integrations → Identity providers → Add → GitHub: встав Client ID і Client secret.
4. Workers & Pages → Protect all Workers. У Zero Trust → Access залиш у цьому застосунку лише вхід через GitHub і правило Allow зі своєю адресою пошти.
5. Cloudflare → API tokens: токен із шаблону Edit Cloudflare Workers лише для свого акаунта і, якщо є, свого домену.
6. Репозиторій → Settings → Secrets and variables → Actions: секрети `CLOUDFLARE_API_TOKEN` і `CLOUDFLARE_ACCOUNT_ID`; для власного домену ще змінна (Variables) `SITE_DOMAIN`, наприклад `news.example.com`.
7. Actions → site → Run workflow. Адреса сайту буде в підсумку запуску.

Локально:
```bash
python scripts/export_site.py && cd site && npm ci && npm run dev
```

## Семантичний пошук
`pip install fastembed && python scripts/nd.py embed` рахує вектори (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
384 виміри) у таблицю `embeddings`; `search` тоді поєднує BM25 і косинусну близькість (RRF).
