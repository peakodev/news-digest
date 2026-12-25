---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-23"
feature_size: M
---

# CLI — digest-pipeline

> **Знімок:** 2026-12-23, коміт `2425a10`. Виклик: `python scripts/nd.py <команда>`.

## Commands

| Команда | Аргументи й прапорці | Що змінює | Критерії |
|---|---|---|---|
| `collect` | `--hours 24`, `--max-age-hours 72`, `--similar-days 14`, `--similar-k 3`, `--similar-min 0.5`, `--words-min 15`, `--id-days 60`, `--recent-hours 36`, `--snippet-chars 300` | `source_status`, `raw_fetches`, `runs`, `run/candidates.json` | AC-04, AC-05, AC-11, AC-12 |
| `ingest FILE` | шлях до вибору | новини, події, випуск, архів, `run/telegram.json` | AC-06, AC-07, AC-08, AC-09 |
| `summary FILE` | `highlights_uk` і `points`, як у виборі; `--digest ID`, типово останній | новий рядок `digests`, який замінює попередній; архів і Telegram не змінюються | AC-01 |
| `send` | `--wait 480`: скільки секунд чекати випуск на сайті | `deliveries`, повідомлення в Telegram | AC-01, AC-02, AC-03 |
| `preview` | `--digest ID`, `--style summary\|messages\|cards\|list`, `--send`, `--note TEXT` | нічого; з `--send` надсилає тест | AC-13 |
| `embed` | | `embeddings` | AC-05, AC-10 |
| `images` (після знімка, 2026-12-24) | `--limit 300` | `item_images` | site AC-01 |
| `search QUERY` | `-k 15`, `--no-vectors` | нічого | AC-10 |
| `sql QUERY` | `--max-rows 50` | нічого в логу | AC-10 |
| `export-db [PATH]` | типово `news.duckdb` | перезаписує вказаний файл | AC-10 |
| `status` | | нічого | AC-14 |

## Exit codes

| Код | Значення | Де |
|---|---|---|
| 0 | виконано; для `collect` також коли частина джерел недоступна, для `ingest` також коли є `WARN` | усі |
| 1 | не доставлено все; для `ingest` у виборі немає `points`, нічого не записано; або необроблена помилка Python | `send`, `preview --send`, усі |
| 2 | неправильні аргументи | усі |
| 3 | не налаштовано: немає змінних Telegram або `fastembed` | `send`, `preview --send`, `embed` |

`send | tail` та інші конвеєри ховають код виходу; перевіряй його окремо.

## Environment

| Змінна | Типове значення | Призначення |
|---|---|---|
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | немає | доставка; значення ніколи не друкувати |
| `ND_SOURCES` | `config/sources.toml` | інший список джерел |
| `ND_EMBED_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | модель векторів |
| `ND_TG_STYLE` | `summary` | вигляд випуску |
| `ND_SITE_URL` | `https://peakodev.github.io/news-digest/` | куди веде summary і де `send` чекає випуск |

## Files

### `run/candidates.json` — `collect` → Редактор

| Поле | Зміст |
|---|---|
| `run_id`, `since`, `collected_at` | запуск і вікно збору |
| `candidates[]` | `fetch_id`, `source_id`, `source`, `rubric_hint`, `priority`, `title`, `url`, `published_at`, `snippet`, `similar[]`, `from_page` |
| `candidates[].similar[]` | `item_id`, `title_uk`, `date`; `sim`, коли є вектори; `same_id`, коли збігся номер arXiv або CVE |
| `page_sources[]` | сторінки, які Редактор читає сам |
| `recent_titles[]` | заголовки за 36 годин; за 4 дні, коли векторів немає |
| `known_ids` | номер arXiv або CVE → `item_id` новин за 60 днів |
| `similar_by` | модель або `null` |
| `failed_sources[]` | недоступні джерела |

### `run/selection.json` — Редактор → `ingest`

Повний зразок: [`CLAUDE.md`](../../../../CLAUDE.md), розділ «Формат `run/selection.json`».

| Поле новини | Обов'язкове | Якщо немає або хибне |
|---|---|---|
| `urls` | так | новину пропущено, `WARN` |
| `rubric` | ні | `tech`; невідома рубрика також `tech`, із `WARN` |
| `update_of` | ні | невідомий id: записано як нову, `WARN` |
| `importance` | ні | 3 |
| `include_in_digest` | ні | `true` |
| `headline` | ні | `false` |
| `title_uk`, `summary_uk` | за runbook | порожній рядок без попередження |
| інші | ні | порожнє значення |

`points[]`, обов'язкові: `rubric`, `title_uk`, `text_uk` і `url` новини з `items`. Пункт без заголовка чи тексту пропущено, з невідомим `url` показано без посилання; обидва з `WARN`.

`skipped[]`: `url`, `reason` і, для дубля, `duplicate_of`.

### `run/telegram.json` — `ingest` → `send`

Після знімка, 2026-12-24: повторний `send` надсилає лише ті повідомлення, яких немає в `deliveries`.

`digest_id`, `run_id`, `messages[]`. Повідомлення це рядок HTML або об'єкт `text`, `preview_url`, `large`.
Повторний `ingest` перезаписує цей файл, а в межах тієї самої хвилини й архів випуску.

## Compatibility

Споживачів двоє: Редактор за `CLAUDE.md` і Читач. Зміна полів або кодів потребує правки `CLAUDE.md` у тому самому PR.
