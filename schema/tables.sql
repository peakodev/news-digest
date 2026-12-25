-- Append-only event log. Each table is stored as Parquet files under data/<table>/date=YYYY-MM-DD/.
-- Rows are never updated or deleted; a change to a news item is a new row in `items` with version+1.

CREATE TABLE runs (
    run_id       VARCHAR,      -- e.g. 20261208T0600Z (UTC)
    kind         VARCHAR,      -- collect
    started_at   TIMESTAMPTZ,
    finished_at  TIMESTAMPTZ,
    status       VARCHAR,
    notes        VARCHAR
);

CREATE TABLE source_status (   -- health of every feed on every run
    run_id       VARCHAR,
    source_id    VARCHAR,
    fetched_at   TIMESTAMPTZ,
    ok           BOOLEAN,
    http_status  INTEGER,
    entries      INTEGER,
    error        VARCHAR
);

CREATE TABLE raw_fetches (     -- every new entry seen in any source (the raw facts)
    fetch_id      VARCHAR,
    run_id        VARCHAR,
    source_id     VARCHAR,     -- 'web' = found by Claude via web search or a page source
    fetched_at    TIMESTAMPTZ,
    url           VARCHAR,
    canonical_url VARCHAR,
    title         VARCHAR,
    published_at  TIMESTAMPTZ,
    snippet       VARCHAR
);

CREATE TABLE items (           -- canonical news items (one event = one item), versioned
    item_id       VARCHAR,     -- n20261208-ab12cd
    version       INTEGER,
    recorded_at   TIMESTAMPTZ,
    run_id        VARCHAR,
    rubric        VARCHAR,     -- models | agents | robotics | quantum | security | science | tech | ukraine
    headline      BOOLEAN,     -- shown in "Головне"
    importance    INTEGER,     -- 1..5
    title_uk      VARCHAR,
    title_orig    VARCHAR,
    summary_uk    VARCHAR,
    tags          VARCHAR[],
    entities      VARCHAR[],   -- companies, models, products, people
    published_at  TIMESTAMPTZ,
    first_seen_at TIMESTAMPTZ,
    source_ids    VARCHAR[]
);

CREATE TABLE item_urls (       -- every URL that reports an item (dedup key)
    item_id       VARCHAR,
    url           VARCHAR,
    canonical_url VARCHAR,
    run_id        VARCHAR,
    recorded_at   TIMESTAMPTZ
);

CREATE TABLE item_events (     -- created | updated | merged (dup of item_id) | skipped (irrelevant)
    event_id      VARCHAR,
    item_id       VARCHAR,
    run_id        VARCHAR,
    event_at      TIMESTAMPTZ,
    event         VARCHAR,
    canonical_url VARCHAR,
    detail        VARCHAR
);

CREATE TABLE item_links (      -- story threads: follow-ups, same topic, rebuttals
    item_id      VARCHAR,
    related_id   VARCHAR,
    kind         VARCHAR,
    run_id       VARCHAR,
    recorded_at  TIMESTAMPTZ
);

CREATE TABLE digests (
    digest_id     VARCHAR,
    run_id        VARCHAR,
    created_at    TIMESTAMPTZ,
    highlights_uk VARCHAR,
    md_path       VARCHAR,
    item_count    INTEGER,
    points        STRUCT(rubric VARCHAR, title VARCHAR, text VARCHAR, item_id VARCHAR)[],  -- the summary; NULL before 2026-12-25
    recorded_at   TIMESTAMPTZ  -- set on a row that replaces an earlier one of the same digest_id
);

CREATE TABLE digest_items (
    digest_id  VARCHAR,
    item_id    VARCHAR,
    position   INTEGER,
    rubric     VARCHAR
);

CREATE TABLE deliveries (
    digest_id    VARCHAR,
    channel      VARCHAR,      -- telegram
    sent_at      TIMESTAMPTZ,
    ok           BOOLEAN,
    message_ids  VARCHAR[],
    error        VARCHAR
);

CREATE TABLE item_images (     -- the picture a source page offers for link previews (og:image)
    item_id     VARCHAR,
    image_url   VARCHAR,       -- NULL: looked for and not found
    page_url    VARCHAR,       -- the page that names it
    recorded_at TIMESTAMPTZ
);
CREATE TABLE embeddings (
    item_id     VARCHAR,
    model       VARCHAR,
    dim         INTEGER,
    vec         FLOAT[],       -- cast to FLOAT[dim] for array_cosine_distance / HNSW
    recorded_at TIMESTAMPTZ
);

-- Current state = latest version of each item.
CREATE VIEW current_items AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY item_id ORDER BY version DESC) AS rn FROM items
) WHERE rn = 1;

-- Items with all their URLs and the digests they appeared in.
CREATE VIEW item_overview AS
SELECT c.item_id, c.first_seen_at, c.rubric, c.importance, c.title_uk, c.summary_uk, c.entities,
       (SELECT list(DISTINCT u.url) FROM item_urls u WHERE u.item_id = c.item_id) AS urls,
       (SELECT list(DISTINCT d.digest_id) FROM digest_items d WHERE d.item_id = c.item_id) AS digests
FROM current_items c;
