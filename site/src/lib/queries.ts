// Ready questions for the SQL page: each shows one more thing that DuckDB can do.
export const QUERIES: { name: string; sql: string }[] = [
  {
    name: 'Останні новини',
    sql: `SELECT shown_at, rubric, title, tags
FROM news
ORDER BY shown_at DESC
LIMIT 20`,
  },
  {
    name: 'Скільки новин за днями',
    sql: `-- bar() малює стовпчик просто в таблиці
SELECT shown_at::DATE AS day, count(*) AS news, bar(count(*), 0, 100, 20) AS chart
FROM news
GROUP BY day
ORDER BY day DESC
LIMIT 30`,
  },
  {
    name: 'Теги останнього тижня',
    sql: `-- unnest() перетворює список тегів на рядки
WITH week AS (
  SELECT unnest(tags) AS tag
  FROM news
  WHERE shown_at > (SELECT max(shown_at) FROM news) - INTERVAL 7 DAY
)
SELECT tag, count(*) AS news
FROM week
GROUP BY tag
ORDER BY news DESC
LIMIT 20`,
  },
  {
    name: 'Що згадують разом із Claude',
    sql: `SELECT tag, count(*) AS together
FROM (SELECT unnest(tags) AS tag FROM news WHERE list_contains(tags, 'claude'))
WHERE tag <> 'claude'
GROUP BY tag
ORDER BY together DESC
LIMIT 20`,
  },
  {
    name: 'Джерела за категоріями',
    sql: `-- QUALIFY лишає три найчастіші сайти в кожній категорії
SELECT rubric, s.name AS site, count(*) AS news
FROM (SELECT rubric, unnest(sources) AS s FROM news)
GROUP BY rubric, site
QUALIFY row_number() OVER (PARTITION BY rubric ORDER BY news DESC, site) <= 3
ORDER BY rubric, news DESC`,
  },
  {
    name: 'Які є колонки',
    sql: 'DESCRIBE news',
  },
];
