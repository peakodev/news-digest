---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-23"
feature_size: "M"
---

# Data model — digest-pipeline

> **Знімок:** 2026-12-23, коміт `2425a10`. Джерело правди: [`schema/tables.sql`](../../../schema/tables.sql). Схема не змінюється, тому staged-міграцій немає.

## ER diagram

Зв'язки логічні: у схемі немає первинних і зовнішніх ключів. `PK` і `FK` нижче позначають роль колонки.

```mermaid
erDiagram
    RUNS ||--o{ SOURCE_STATUS : checks
    RUNS ||--o{ RAW_FETCHES : collects
    RUNS ||--o{ ITEMS : records
    RUNS ||--o| DIGESTS : produces
    ITEMS ||--o{ ITEM_URLS : cites
    ITEMS ||--o{ ITEM_EVENTS : has
    ITEMS ||--o{ ITEM_LINKS : relates
    ITEMS ||--o| EMBEDDINGS : vectorised
    DIGESTS ||--o{ DIGEST_ITEMS : contains
    ITEMS ||--o{ DIGEST_ITEMS : appears
    DIGESTS ||--o{ DELIVERIES : sent
    RUNS {
        varchar run_id PK
        timestamptz started_at
        varchar status
    }
    SOURCE_STATUS {
        varchar run_id FK
        varchar source_id
        boolean ok
    }
    RAW_FETCHES {
        varchar fetch_id PK
        varchar run_id FK
        varchar canonical_url
    }
    ITEMS {
        varchar item_id PK
        integer version PK
        varchar run_id FK
        varchar rubric
        varchar title_uk
    }
    ITEM_URLS {
        varchar item_id FK
        varchar canonical_url
    }
    ITEM_EVENTS {
        varchar event_id PK
        varchar item_id FK
        varchar event
    }
    ITEM_LINKS {
        varchar item_id FK
        varchar related_id FK
        varchar kind
    }
    DIGESTS {
        varchar digest_id PK
        varchar run_id FK
        integer item_count
    }
    DIGEST_ITEMS {
        varchar digest_id FK
        varchar item_id FK
        integer position
    }
    DELIVERIES {
        varchar digest_id FK
        boolean ok
        timestamptz sent_at
    }
    EMBEDDINGS {
        varchar item_id FK
        varchar model
        integer dim
    }
```

## Entities

Спільне для всіх: колонки допускають `NULL`, обмежень `UNIQUE`, `CHECK`, `DEFAULT` немає. Час у UTC. Записи лише додаються.

### Агрегат «Запуск»

#### `runs` (57 рядків)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `run_id` | VARCHAR | логічний PK | `YYYYMMDDTHHMMZ` |
| `kind` | VARCHAR | | завжди `collect` |
| `started_at`, `finished_at` | TIMESTAMPTZ | | межі `collect`, а не всього запуску |
| `status` | VARCHAR | | завжди `ok`: рядок пишеться лише після успіху |
| `notes` | VARCHAR | | вікно збору, `since=…` |

#### `source_status` (1961)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `run_id`, `source_id` | VARCHAR | логічний PK разом | джерело з `config/sources.toml` |
| `fetched_at` | TIMESTAMPTZ | | |
| `ok` | BOOLEAN | | |
| `http_status` | INTEGER | | `NULL`, коли відповіді не було |
| `entries` | INTEGER | | усі записи джерела, не лише нові |
| `error` | VARCHAR | | до 300 символів |

#### `raw_fetches` (7468)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `fetch_id` | VARCHAR | логічний PK | хеш `run_id` і адреси |
| `run_id`, `source_id` | VARCHAR | | `web` означає, що адресу додав Редактор |
| `fetched_at` | TIMESTAMPTZ | | |
| `url`, `canonical_url` | VARCHAR | | 3652 унікальні канонічні адреси |
| `title` | VARCHAR | | |
| `published_at` | TIMESTAMPTZ | | порожньо для сторінок |
| `snippet` | VARCHAR | | до 700 символів |

### Агрегат «Новина»

#### `items` (1155 версій, 1101 новина)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `item_id` | VARCHAR | логічний PK із `version` | `n<дата>-<6 hex>`; можливий збіг, див. SAD R-05 |
| `version` | INTEGER | | від 1, найбільша є поточною |
| `recorded_at` | TIMESTAMPTZ | | час версії |
| `run_id` | VARCHAR | логічний FK | |
| `rubric` | VARCHAR | | 8 значень |
| `headline` | BOOLEAN | | новина в «Головному» |
| `importance` | INTEGER | | 1–5, межі не перевіряються |
| `title_uk`, `title_orig`, `summary_uk` | VARCHAR | | |
| `tags`, `entities`, `source_ids` | VARCHAR[] | | |
| `published_at` | TIMESTAMPTZ | | |
| `first_seen_at` | TIMESTAMPTZ | | зберігається між версіями |

#### `item_urls` (1374)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `item_id` | VARCHAR | логічний FK | |
| `url`, `canonical_url` | VARCHAR | | ключ пошуку повторів |
| `run_id`, `recorded_at` | VARCHAR, TIMESTAMPTZ | | адреси всіх версій накопичуються |

#### `item_events` (2604)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `event_id` | VARCHAR | логічний PK | випадковий |
| `item_id` | VARCHAR | логічний FK | порожньо для `skipped` |
| `run_id`, `event_at` | VARCHAR, TIMESTAMPTZ | | |
| `event` | VARCHAR | | `created` 1102, `updated` 53, `merged` 290, `skipped` 1159 |
| `canonical_url` | VARCHAR | | лише для `merged` і `skipped` |
| `detail` | VARCHAR | | причина або примітка |

#### `item_links` (268)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `item_id`, `related_id` | VARCHAR | логічний FK | `related_id` не перевіряється; неіснуючих зараз 0 |
| `kind` | VARCHAR | | завжди `related` |
| `run_id`, `recorded_at` | VARCHAR, TIMESTAMPTZ | | |

#### `embeddings` (1101)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `item_id`, `model` | VARCHAR | логічний PK разом | одна модель, `paraphrase-multilingual-MiniLM-L12-v2` |
| `dim` | INTEGER | | 384 |
| `vec` | FLOAT[] | | вектор першої збереженої версії |
| `recorded_at` | TIMESTAMPTZ | | |

### Агрегат «Випуск»

#### `digests` (47)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `digest_id` | VARCHAR | логічний PK | `d<run_id>`; один ручний виняток `d20261212T0548Z-fix` |
| `run_id` | VARCHAR | логічний FK | |
| `created_at` | TIMESTAMPTZ | | |
| `highlights_uk`, `md_path` | VARCHAR | | вступ і шлях до архіву |
| `item_count` | INTEGER | | |
| `points` | STRUCT[] | | з 2026-12-25: summary; `rubric`, `title`, `text`, `item_id` (може бути NULL) |
| `recorded_at` | TIMESTAMPTZ | | лише в рядка, що замінює попередній із тим самим `digest_id`; діє останній |

#### `digest_items` (846)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `digest_id`, `item_id` | VARCHAR | логічний FK | версія новини не зберігається |
| `position` | INTEGER | | порядок у виборі, а не номер у випуску |
| `rubric` | VARCHAR | | `headline` для «Головного» |

#### `deliveries` (49)

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `digest_id` | VARCHAR | логічний FK | кілька рядків, якщо були спроби досилання |
| `channel` | VARCHAR | | завжди `telegram` |
| `sent_at` | TIMESTAMPTZ | | початок спроби |
| `ok` | BOOLEAN | | 45 успішних, 4 ні |
| `message_ids` | VARCHAR[] | | |
| `error` | VARCHAR | | |

**Views.** `current_items` бере найбільшу версію кожної новини; `item_overview` додає адреси й випуски.
**Aggregate roots:** `runs`, `items`, `digests`.

## Indexes

Сталих індексів немає: база будується в пам'яті на кожну команду.

| Index | Columns | Query it serves |
|---|---|---|
| повнотекстовий, тимчасовий | заголовки, підсумок, сутності, теги | `search`; будується щоразу |
| розділення файлів `date=` | дата з `run_id` | порядок у репозиторії; запити його не використовують |

## Test fixtures

Фабрик і фікстур немає. Що потрібно, описує [план тестів](./test-plan.md#test-data).
