// The same "all news" as news.ts, asked in SQL: DuckDB runs in this browser and reads one Parquet file.
// Loaded only when the reader chooses it, because DuckDB and its Parquet extension are about 10 MB.
import { AsyncDuckDB, PACKAGE_VERSION, VoidLogger, type AsyncDuckDBConnection } from '@duckdb/duckdb-wasm';
import workerUrl from '@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url';
import type { NewsItem } from './feed';
import { words, type Catalog, type Engine, type Query } from './news';

const quote = (s: string) => `'${s.replace(/'/g, "''")}'`;

/** GitHub Pages marks every file as new after each issue, so DuckDB is kept here and not in the usual cache. */
async function packed(url: string): Promise<Response> {
  const get = async () => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r;
  };
  try {
    const store = await caches.open('duckdb');
    const known = await store.match(url);
    if (known) return known;
    const fresh = await get();
    for (const old of await store.keys()) await store.delete(old);
    await store.put(url, fresh.clone());
    return fresh;
  } catch {
    return get(); // private windows may refuse storage
  }
}

async function start(table: string): Promise<AsyncDuckDBConnection> {
  const file = await packed(new URL(`duckdb/duckdb-eh-${PACKAGE_VERSION}.wasm.packed`, document.baseURI).href);
  const news = await fetch(table);
  if (!news.ok) throw new Error(`${table}: ${news.status}`);
  const wasm = await new Response(file.body!.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  const url = URL.createObjectURL(new Blob([wasm], { type: 'application/wasm' }));
  const db = new AsyncDuckDB(new VoidLogger(), new Worker(workerUrl));
  try {
    await db.instantiate(url);
  } finally {
    URL.revokeObjectURL(url);
  }
  // Whole and not in ranges: GitHub Pages reports the packed size of the file, and DuckDB then looks for its end in the wrong place.
  await db.registerFileBuffer('news.parquet', new Uint8Array(await news.arrayBuffer()));
  const connection = await db.connect();
  // The Parquet extension lies next to DuckDB, see tools/pack-duckdb.mjs.
  await connection.query(`SET custom_extension_repository = ${quote(new URL('duckdb', document.baseURI).href)}`);
  await connection.query("CREATE VIEW news AS FROM read_parquet('news.parquet')");
  return connection;
}

const escapeRegex = (s: string) => s.replace(/[.*+?^${}()|[\]\\-]/g, '\\$&');

function conditions(q: Query): { base: string[]; category: string[] } {
  const base = q.tags.map((t) => `list_contains(tags, ${quote(t)})`);
  for (const w of words(q.text)) {
    base.push(`regexp_matches(translate(lower(concat_ws(' ', title, summary, tag_names)), '’ʼ\`', ''''''''), ${quote(`(^|[^\\p{L}\\p{N}_])${escapeRegex(w)}`)})`);
  }
  return { base, category: q.category === 'all' ? [] : [`rubric = ${quote(q.category)}`] };
}
const where = (list: string[]) => (list.length ? `\nWHERE ${list.join('\n  AND ')}` : '');

export async function duckEngine(catalog: Catalog): Promise<Engine> {
  const begun = performance.now();
  const db = await start(`data/news.parquet?v=${catalog.latest}`);
  const startMs = performance.now() - begun;
  const names = new Map(catalog.tags);
  const place = new Map(catalog.tags.map(([id], i) => [id, i]));

  return async (q, from, size) => {
    const { base, category } = conditions(q);
    const page = `SELECT * FROM news${where([...base, ...category])}\nORDER BY shown_at DESC, place DESC\nLIMIT ${size} OFFSET ${from}`;
    const perRubric = `SELECT rubric, count(*)::INT AS n FROM news${where(base)}\nGROUP BY rubric`;
    const perTag = `SELECT tag, count(*)::INT AS n\nFROM (SELECT unnest(tags) AS tag FROM news${where([...base, ...category])})\nGROUP BY tag ORDER BY n DESC`;
    const asked = performance.now();
    const rows = async (sql: string) => (await db.query(sql)).toArray().map((r) => r.toJSON());
    const items = await rows(page);
    const rubrics = new Map((await rows(perRubric)).map((r) => [r.rubric as string, r.n as number]));
    const tags = await rows(perTag);
    const all = [...rubrics.values()].reduce((a, b) => a + b, 0);
    return {
      total: q.category === 'all' ? all : rubrics.get(q.category) ?? 0,
      categories: [
        { key: 'all', name: 'Усі', count: all },
        ...Object.entries(catalog.rubrics).map(([key, name]) => ({ key, name, count: rubrics.get(key) ?? 0 }))
          .filter((c) => c.count || c.key === q.category),
      ],
      tags: tags.filter((t) => !q.tags.includes(t.tag))
        .sort((a, b) => b.n - a.n || place.get(a.tag)! - place.get(b.tag)!)
        .map((t) => ({ id: t.tag, name: names.get(t.tag) ?? t.tag, count: t.n })),
      items: items.map((r) => ({
        ...r,
        at: r.shown_at,
        tags: [...r.tags].map((id: string) => ({ id, name: names.get(id) ?? id })),
        sources: JSON.parse(r.sources),
      }) as unknown as NewsItem),
      report: { startMs, queryMs: performance.now() - asked, sql: [page, perRubric, perTag].join(';\n\n') },
    };
  };
}
