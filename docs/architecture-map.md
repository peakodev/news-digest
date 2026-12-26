---
status: current
mode: current
updated_at: "2026-12-24"
reflects_commit: "2425a10"
language: "python 3.11+"
build_cmd: ""
test_cmd: ""
lint_cmd: ""
migration_tool: ""
frontend: ""
---

# Architecture map — news-digest (Брехунець)

> **Поточна** архітектура: що існує на 2026-12-23. Оновлюй через `survey`, коли код піде далі за `reflects_commit`.
> Коміт `2425a10` лежить у гілці `claude/project-thread-d9rpds`; код у `main` (`ad70ff4`) такий самий.

## Stack

- Language / runtime: Python, мінімум 3.11 через `tomllib` (`scripts/nd.py:29`); версію в репозиторії не закріплено. Перевірено на 3.13.
- Libraries: `duckdb>=1.4`, `feedparser>=6.0`, `fastembed>=0.4` (`requirements.txt:1-3`). Lock-файла немає.
- Agent runtime: заплановані сесії Claude Code, інструкція в `CLAUDE.md:11-36`.
- Build / test / lint: немає. Немає також CI (теки `.github/` не існує).

## C4 — system as it is

```mermaid
C4Container
    title Current containers — news-digest
    Person(reader, "Читач / Оператор", "Назар")
    System_Ext(sched, "Планувальник Claude Code", "запуск о 07:48 і 18:48 за Києвом")
    Container(editor, "Редактор", "сесія Claude Code + CLAUDE.md", "відбирає, групує, переказує")
    Container(nd, "nd.py", "Python CLI", "збір, лог, рендер, доставка, пошук")
    ContainerDb(log, "Лог", "Parquet у git + DuckDB", "11 таблиць, лише дозапис")
    ContainerDb(archive, "Архів випусків", "Markdown у git", "digests/YYYY/MM/DD-HHMM.md")
    System_Ext(sources, "Джерела новин", "31 RSS, 12 сторінок і Telegram-канал")
    System_Ext(tg, "Telegram Bot API", "канал доставки")
    System_Ext(hf, "Hugging Face", "модель ембедингів")
    Rel(sched, editor, "стартує нову сесію", "cron")
    Rel(editor, nd, "викликає команди", "shell + JSON-файли")
    Rel(editor, sources, "дочитує сторінки", "WebFetch")
    Rel(nd, sources, "збирає записи", "HTTPS")
    Rel(nd, log, "дописує і читає", "DuckDB")
    Rel(nd, archive, "пише випуск", "файл")
    Rel(nd, tg, "надсилає повідомлення", "HTTPS")
    Rel(nd, hf, "завантажує модель", "HTTPS")
    Rel(tg, reader, "доставляє випуск", "месенджер")
    Rel(reader, nd, "шукає в лозі", "SQL / search")
```

## Module inventory

Код додатка це один файл `scripts/nd.py` на 950 рядків. Шарів domain/app/infra немає; межі позначено коментарями-розділювачами.

| Module | Path | Layers | Wired at | Responsibility |
|---|---|---|---|---|
| helpers | `scripts/nd.py:73-122` | — | — | канонічний URL, хеші, очищення HTML, час |
| storage | `scripts/nd.py:125-179` | — | усі команди | завантажити Parquet у DuckDB, дописати новий файл |
| collect | `scripts/nd.py:182-437` | — | `scripts/nd.py:911` | RSS, сторінки за `link_pattern`, схожі новини |
| ingest + render | `scripts/nd.py:440-707` | — | `scripts/nd.py:920` | записати вибір Редактора, зібрати Markdown і повідомлення |
| send | `scripts/nd.py:710-770` | — | `scripts/nd.py:923` | доставити в Telegram, записати результат |
| embed + search | `scripts/nd.py:773-864` | — | `scripts/nd.py:930` | вектори, гібридний пошук |
| sql / export / status | `scripts/nd.py:867-905` | — | `scripts/nd.py:936` | запити, локальна база, стан джерел |
| schema | `schema/tables.sql` | — | `scripts/nd.py:131` | 11 таблиць, 2 view |
| sources | `config/sources.toml` | — | `scripts/nd.py:120` | 44 джерела |
| profile | `config/profile.md` | — | `CLAUDE.md:26` | критерії відбору для Редактора |
| runbook | `CLAUDE.md` | — | читає сесія | 9 кроків запуску, формат вибору |

## Conventions (cited — the rules a new feature must match)

- **Module wiring / registration:** підкоманда `argparse` з `set_defaults(fn=…)`; функція повертає код виходу — `scripts/nd.py:908-946`.
- **Error handling:** збій джерела стає рядком у `source_status`, запуск триває — `scripts/nd.py:267-274`; помилки вибору друкуються як `WARN` — `scripts/nd.py:462`; код 3 означає «не налаштовано» — `scripts/nd.py:765`.
- **IDs:** `run_id` це UTC-час, `item_id` це `n<дата>-<6 hex від SHA-1 першого канонічного URL>` — `scripts/nd.py:442`; `digest_id` це `d<run_id>`.
- **Persistence / DB access:** DuckDB в пам'яті завантажує весь лог на кожну команду — `scripts/nd.py:127`; запис лише новим файлом — `scripts/nd.py:145`.
- **Migrations:** інструмента немає. Файли читаються з `union_by_name`, але вибірка називає всі колонки схеми — `scripts/nd.py:127`.
- **Tests:** немає.
- **Inter-module communication:** прямі виклики; між Редактором і скриптом файли `run/*.json` (не в git) — `scripts/nd.py:391`, `scripts/nd.py:532`.
- **Time:** у даних UTC, для Читача `Europe/Kyiv` — `scripts/nd.py:45`.
- **Config:** змінні `ND_SOURCES`, `ND_EMBED_MODEL`, `ND_TG_STYLE`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.

## Datastores

| Store | Engine | Accessed via | Notes |
|---|---|---|---|
| `data/<table>/date=…/<run_id>-N.parquet` | Parquet zstd | DuckDB в пам'яті | 5,4 МБ, з них `raw_fetches` 2,2 МБ і `embeddings` 1,6 МБ |
| `digests/YYYY/MM/DD-HHMM.md` | Markdown | файл | 0,8 МБ |
| `run/*.json` | JSON | файл | робочі файли запуску, зникають разом із контейнером |

## Frontend / UI foundation

<!-- N/A: no frontend -->

## Where things live / closest precedents

- Нове джерело → запис у `config/sources.toml`; сторінка без RSS потребує `link_pattern` (зразок: `anthropic-news`).
- Нова команда → функція `cmd_*` і підкоманда, зразок `cmd_preview` (`scripts/nd.py:691`).
- Новий вигляд повідомлень → гілка стилю в `render` (`scripts/nd.py:583`), перевірка через `preview`.
- Нове поле логу → `schema/tables.sql` і місце запису; спершу прочитай обмеження про міграції нижче.
- Зміна правил відбору → `config/profile.md`; зміна кроків запуску → `CLAUDE.md`.

## Constraints & known tech-debt

- `data/` лише доповнюється (`CLAUDE.md:7`). Виправлення даних іде новою версією запису.
- Коміти випусків потрапляють у гілки `claude/project-thread-*`; `main` відстає на 9 комітів. Свіжий клон може не бачити останніх новин. Деталі: [SAD §11](./features/digest-pipeline/sad.md#11-risks-and-technical-debt).
- Нова колонка в схемі, якої немає в жодному старому файлі, зламає читання: вибірка у `connect()` називає її явно. Щойно є хоч один файл із колонкою, решта читається як `NULL`.
- Тестів, лінтера й CI немає, тому регресію видно лише у випуску.
- Розклад, промпт задачі й змінні середовища живуть у налаштуваннях Claude Code, не в репозиторії.
- Відкриті PR #3, #4, #6 змінюють `scripts/nd.py`; після їх мерджу номери рядків тут зсунуться.

## Reconciliation with the authored architecture doc

Окремого архітектурного документа немає. Карту звірено з `README.md` і `CLAUDE.md`. Розбіжності:

- `README.md` і задача за розкладом кажуть пушити в `main`; насправді з 2026-12-20 коміти лишаються в гілках сесій.
- У runbook немає кроку «підтягнути останню гілку випуску перед `collect`»; сесії роблять це з пам'яті проєкту.
- Docstring `render` (`scripts/nd.py:583`) описує старий макет «повідомлення на рубрику»; типовий стиль тепер `messages`.
