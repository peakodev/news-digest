// All the news of the archive: a light catalog says what exists, the news themselves come in small parts.
// Contract: docs/features/site/contracts/feed.md
import type { Category, NewsItem, Tag } from './feed';

export interface Catalog {
  /** Names this export. It goes into the address of every part, so a browser never mixes two exports. */
  build: string;
  part: number;
  rubrics: Record<string, string>;
  tags: [id: string, name: string][];
  newest: number[];
  rubric: number[];
  tagged: number[][];
}
export interface Query { category: string; tags: string[]; text: string }
export interface TagCount extends Tag { count: number }
type Load = <T>(path: string) => Promise<T>;

/** Must match `words` in scripts/export_site.py, but a word from the reader stays whole. */
export function words(text: string): string[] {
  const clean = text.toLowerCase().replace(/[’ʼ`]/g, "'");
  const found = clean.match(/[\p{L}\p{N}_]+(?:[.'-][\p{L}\p{N}_]+)*/gu) ?? [];
  return [...new Set(found)].filter((w) => [...w].length > 1);
}

const shard = (word: string) => [...word].slice(0, 2).map((c) => c.codePointAt(0)!.toString(16)).join('-');

/** News that have every word, or a word that begins with it. */
async function withWords(text: string, load: Load): Promise<Set<number>> {
  const sets = await Promise.all(words(text).map(async (word) => {
    // No file means that no news has such a word.
    const known = await load<Record<string, number[]> | null>(`words/${shard(word)}.json`);
    return new Set(Object.entries(known ?? {}).flatMap(([w, news]) => (w.startsWith(word) ? news : [])));
  }));
  const [first = new Set<number>(), ...rest] = sets.sort((a, b) => a.size - b.size);
  return new Set([...first].filter((n) => rest.every((s) => s.has(n))));
}

export interface Found {
  total: number;
  categories: Category[];
  tags: TagCount[];
  items: NewsItem[];
  report?: { startMs: number; queryMs: number; sql: string };
}
/** One page of the news that match, the newest first. There are two: `partsEngine` here and DuckDB in duck.ts. */
export type Engine = (query: Query, from: number, size: number) => Promise<Found>;

export function partsEngine(catalog: Catalog, loadFile: Load): Engine {
  const load: Load = (path) => loadFile(`${path}?v=${catalog.build}`);
  return async (query, from, size) => {
    const wanted = query.tags.map((id) => catalog.tags.findIndex((t) => t[0] === id));
    const hits = words(query.text).length ? await withWords(query.text, load) : null;
    const matching = catalog.newest.filter((n) => (!hits || hits.has(n)) && wanted.every((t) => catalog.tagged[n]!.includes(t)));

    // Counts of categories ignore the chosen category: they say what another choice would give.
    const rubrics = Object.entries(catalog.rubrics);
    const perRubric = rubrics.map(() => 0);
    for (const n of matching) perRubric[catalog.rubric[n]!]!++;
    const chosen = rubrics.findIndex(([key]) => key === query.category);
    const places = chosen < 0 ? matching : matching.filter((n) => catalog.rubric[n] === chosen);

    const perTag = new Map<number, number>();
    for (const n of places) for (const t of catalog.tagged[n]!) perTag.set(t, (perTag.get(t) ?? 0) + 1);

    return {
      total: places.length,
      categories: [
        { key: 'all', name: 'Усі', count: matching.length },
        ...rubrics.map(([key, name], i) => ({ key, name, count: perRubric[i]! })).filter((c) => c.count || c.key === query.category),
      ],
      tags: [...perTag]
        .filter(([t]) => !wanted.includes(t))
        .sort((a, b) => b[1] - a[1] || a[0] - b[0])
        .map(([t, count]) => ({ id: catalog.tags[t]![0], name: catalog.tags[t]![1], count })),
      items: await read(catalog, places.slice(from, from + size), load),
    };
  };
}

/** One news by its id, for its own page. */
export async function oneNews(catalog: Catalog, id: string, loadFile: Load): Promise<NewsItem | undefined> {
  const load: Load = (path) => loadFile(`${path}?v=${catalog.build}`);
  const place = (await load<string[]>('ids.json')).indexOf(id);
  return place < 0 ? undefined : (await read(catalog, [place], load))[0];
}

async function read(catalog: Catalog, places: number[], load: Load): Promise<NewsItem[]> {
  const numbers = [...new Set(places.map((n) => Math.floor(n / catalog.part)))];
  const parts = new Map(await Promise.all(numbers.map(async (p) => [p, await load<NewsItem[]>(`news/${p}.json`)] as const)));
  return places.map((n) => parts.get(Math.floor(n / catalog.part))![n % catalog.part]!);
}
