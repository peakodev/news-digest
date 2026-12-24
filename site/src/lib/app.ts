import {
  categories, esc, issueDate, newsUrl, renderCategories, renderItem, rich, tagUrl,
  type Index, type Issue, type IssueHead, type Item,
} from './feed';
import type { Duck, Table } from './duck';
import { QUERIES } from './queries';
import { oneNews, partsEngine, type Catalog, type Engine, type Found, type Query, type TagCount } from './news';

type View = 'latest' | 'all' | 'archive' | 'saved' | 'issue' | 'news' | 'sql';

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const TITLES: Record<View, string> = {
  latest: 'Останні новини', issue: 'Випуск', news: 'Новина', all: 'Усі новини', archive: 'Архів', saved: 'Збережені', sql: 'SQL над новинами',
};
const PAGE = 20;
const TAGS = 8;
const latestId = document.body.dataset.latest!;
const shown = new Map<string, Item>();
let renderToken = 0;
let pagesShown = 1;
const OFFLINE = 'Не вдалося завантажити. Перевір з’єднання й онови сторінку.';

// ---------------------------------------------------------------- data

// The site is one page with hash routes, so the data path is relative to it.
const cache = new Map<string, Promise<unknown>>();
function load<T>(path: string): Promise<T> {
  let hit = cache.get(path);
  if (!hit) {
    hit = fetch(`data/${path}`).then((r) => {
      if (r.status === 404 && path.startsWith('words/')) return null;
      if (!r.ok) throw new Error(`${path}: ${r.status}`);
      return r.json();
    });
    hit.catch(() => cache.delete(path));
    cache.set(path, hit);
  }
  return hit as Promise<T>;
}

function readSaved(): Record<string, Item> {
  try {
    return JSON.parse(localStorage.getItem('brekhunets-saved') ?? '{}');
  } catch {
    return {};
  }
}

// ---------------------------------------------------------------- drawing

function status(text: string) {
  $('status').textContent = text;
  $('status').hidden = !text;
}

function markSaved() {
  const saved = readSaved();
  for (const el of document.querySelectorAll<HTMLElement>('.item')) {
    const on = el.dataset.id! in saved;
    const button = el.querySelector<HTMLButtonElement>('[data-act=save]')!;
    button.setAttribute('aria-pressed', String(on));
    button.querySelector('span')!.textContent = on ? 'Збережено' : 'Зберегти';
  }
}

function filter(category: string) {
  for (const b of document.querySelectorAll<HTMLElement>('#cats button')) {
    b.setAttribute('aria-pressed', String(b.dataset.cat === category));
  }
  for (const el of document.querySelectorAll<HTMLElement>('.item')) {
    el.hidden = category !== 'all' && el.dataset.rubric !== category;
  }
}

function draw(items: Item[], rubrics: Record<string, string>, issuedAt = '') {
  shown.clear();
  for (const i of items) shown.set(i.id, i);
  $('list').innerHTML = items.map((i) => renderItem(i, rubrics, issuedAt)).join('');
  $('cats').innerHTML = renderCategories(categories(items, rubrics), 'all');
  markSaved();
}

function drawIssue(issue: Issue, rubrics: Record<string, string>) {
  $('date').textContent = issueDate(issue.created_at);
  $('highlights').innerHTML = rich(issue.highlights);
  $('intro').hidden = !issue.highlights;
  draw(issue.items, rubrics, issue.created_at);
}

/** Shows the button for the next page; without `next` there is nothing more. */
function offerMore(next?: () => Promise<void>) {
  const button = $<HTMLButtonElement>('next');
  button.hidden = !next;
  button.disabled = false;
  button.onclick = next ? () => {
    button.disabled = true;
    next().catch(() => {
      button.disabled = false;
      status(OFFLINE);
    });
  } : null;
}

const pastIssue = (i: IssueHead) =>
  `<a class="past" href="#/issue/${esc(i.id)}"><span class="meta"><span>${esc(issueDate(i.created_at))}</span><span>Новин: ${i.count}</span></span><span class="past-text">${rich(i.highlights)}</span></a>`;

async function drawArchive(index: Index, token: number, pages: number) {
  let part = index.older;
  $('list').innerHTML = index.issues.map(pastIssue).join('');
  const next = async () => {
    const issues = await load<IssueHead[]>(`archive/${part - 1}.json`);
    if (token !== renderToken) return;
    part--;
    pagesShown++;
    $('list').insertAdjacentHTML('beforeend', issues.map(pastIssue).join(''));
    offerMore(part ? next : undefined);
  };
  offerMore(part ? next : undefined);
  while (part && pagesShown < pages && token === renderToken) await next();
}

function query(): Query {
  const params = new URLSearchParams(location.hash.split('?')[1] ?? '');
  return { category: params.get('cat') ?? 'all', tags: params.getAll('tag'), text: params.get('q') ?? '' };
}

function queryUrl(q: Query): string {
  const params = new URLSearchParams();
  if (q.text) params.set('q', q.text);
  if (q.category !== 'all') params.set('cat', q.category);
  for (const t of q.tags) params.append('tag', t);
  return `#/all${params.size ? `?${params}` : ''}`;
}

function drawTags(q: Query, catalog: Catalog, tags: TagCount[]) {
  const names = new Map(catalog.tags);
  const chosen = q.tags.map((id) =>
    `<a class="on" href="${esc(queryUrl({ ...q, tags: q.tags.filter((t) => t !== id) }))}" aria-label="Прибрати тег ${esc(names.get(id) ?? id)}">#${esc(names.get(id) ?? id)} <span aria-hidden="true">×</span></a>`);
  const others = tags.map((t, i) =>
    `<a href="${esc(queryUrl({ ...q, tags: [...q.tags, t.id] }))}"${i < TAGS ? '' : ' class="rare"'}>#${esc(t.name)} <span>${t.count}</span></a>`);
  $('tag-list').innerHTML = [...chosen, ...others].join('');
  $('all-tags').hidden = tags.length <= TAGS;
  $('tags').hidden = !chosen.length && !others.length;
}

let duck: Promise<Duck> | undefined;
const usesDuck = () => $<HTMLInputElement>('duck').checked;

async function openDuck(): Promise<Duck> {
  if (!duck) {
    status('Завантажую DuckDB, близько 10 МБ. Наступного разу він візьметься з пам’яті браузера.');
    duck = Promise.all([import('./duck'), load<Catalog>('catalog.json')]).then(([m, catalog]) => m.openDuck(catalog));
    duck.catch(() => { duck = undefined; });
  }
  return duck;
}

async function engine(catalog: Catalog): Promise<Engine> {
  if (!usesDuck()) return partsEngine(catalog, load);
  try {
    return (await openDuck()).engine;
  } catch (e) {
    console.error(e);
    $<HTMLInputElement>('duck').checked = false;
    $('duck-note').textContent = 'DuckDB тут не запустився, тому список зібрано звичайним способом.';
    return partsEngine(catalog, load);
  }
}

function drawReport(report: Found['report']) {
  $('sql').hidden = !report;
  if (!report) return;
  $('duck-note').textContent = `Запуск DuckDB: ${Math.round(report.startMs)} мс, три запити: ${Math.round(report.queryMs)} мс.`;
  $('sql-text').textContent = report.sql;
  $<HTMLAnchorElement>('sql-open').href = sqlUrl(report.sql.split(';')[0]!);
}

const sqlUrl = (sql: string) => `#/sql?${new URLSearchParams({ q: sql })}`;
const ROWS = 200;

type Links = { news: Map<string, string>; tags: Set<string> };
// The last answer stays, so that Back from a news returns to the table and not to an empty page.
let answered: { address: string; table: Table; links: Links } | undefined;

const isNews = (id: unknown): id is string => typeof id === 'string' && /^n\d{8}-[0-9a-f]+$/.test(id);
const link = (url: string, text: string) => `<a href="${esc(url)}">${esc(text)}</a>`;

/** Finds the news behind the titles of an answer, so a query does not have to ask for `id`. */
async function findLinks(db: Duck, { columns, rows }: Table): Promise<Links> {
  const { tags } = await load<Catalog>('catalog.json');
  const at = columns.indexOf('title');
  const titles = at < 0 ? [] : rows.slice(0, ROWS).map((r) => r[at]).filter((t) => typeof t === 'string');
  return { news: titles.length ? await db.byTitle([...new Set(titles)]) : new Map(), tags: new Set(tags.map(([id]) => id)) };
}

/** A title, an id and a tag lead further into the site; everything else is a plain value. */
function linked(column: string, value: unknown, row: unknown[], columns: string[], links: Links): string {
  if (column === 'id' && isNews(value)) return `<td>${link(newsUrl(value), value)}</td>`;
  if (column === 'title' && typeof value === 'string') {
    const own = row[columns.indexOf('id')];
    const id = isNews(own) ? own : links.news.get(value);
    if (id) return `<td>${link(newsUrl(id), value)}</td>`;
  }
  if (column === 'tag' || column === 'tags') {
    const list = Array.isArray(value) ? value : [value];
    if (list.some((t) => links.tags.has(t))) return `<td>${list.map((t) => (links.tags.has(t) ? link(tagUrl(t), t) : esc(String(t)))).join(', ')}</td>`;
  }
  return cell(value);
}

function cell(value: unknown): string {
  if (value === null) return '<td class="none">NULL</td>';
  if (typeof value === 'number' || typeof value === 'bigint') return `<td class="number">${value.toLocaleString('uk-UA')}</td>`;
  const text = Array.isArray(value) ? value.join(', ') : String(value);
  return /^https?:\/\/\S+$/.test(text)
    ? `<td><a href="${esc(text)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a></td>`
    : `<td>${esc(text)}</td>`;
}

function drawTable({ columns, rows, ms }: Table, links: Links) {
  $('answer').innerHTML = `<table><thead><tr>${columns.map((c) => `<th scope="col">${esc(c)}</th>`).join('')}</tr></thead><tbody>${
    rows.slice(0, ROWS).map((r) => `<tr>${r.map((v, i) => linked(columns[i]!, v, r, columns, links)).join('')}</tr>`).join('')}</tbody></table>`;
  status(`Рядків: ${rows.length}${rows.length > ROWS ? `, показано ${ROWS}` : ''}. Запит виконано за ${Math.round(ms)} мс у цьому браузері.`);
}

/** The query stays in the address, so it can be saved or sent. Opening such a link only fills the field. */
async function runSql() {
  const sql = $<HTMLTextAreaElement>('sql-query').value.trim();
  if (!sql) return;
  history.replaceState(null, '', sqlUrl(sql));
  address = location.hash;
  const token = ++renderToken;
  const button = $<HTMLButtonElement>('sql-run');
  button.disabled = true;
  $('answer').innerHTML = '';
  status('Виконую запит…');
  try {
    let db: Duck;
    try {
      db = await openDuck();
    } catch (e) {
      console.error(e);
      if (token === renderToken) status('DuckDB не запустився. Перевір з’єднання або спробуй інший браузер.');
      return;
    }
    const table = await db.run(sql);
    const links = await findLinks(db, table);
    if (token !== renderToken) return;
    answered = { address, table, links };
    drawTable(table, links);
  } catch (e) {
    if (token !== renderToken) return;
    status('');
    $('answer').innerHTML = `<pre class="wrong" role="alert">${esc(e instanceof Error ? e.message : String(e))}</pre>`;
  } finally {
    button.disabled = false;
  }
}

async function drawNews(id: string, token: number) {
  const catalog = await load<Catalog>('catalog.json');
  const item = await oneNews(catalog, id, load);
  if (token !== renderToken) return;
  if (!item) {
    status('Такої новини на сайті немає.');
    return;
  }
  shown.clear();
  shown.set(item.id, item);
  $('list').innerHTML = renderItem({ ...item, headline: true, published_at: item.at }, catalog.rubrics, '')
    + (item.issue ? `<a class="whole" href="#/issue/${esc(item.issue)}">Увесь випуск із цією новиною</a>` : '');
  markSaved();
}

async function drawAll(token: number, pages: number) {
  const q = query();
  const catalog = await load<Catalog>('catalog.json');
  $('duck-note').textContent = '';
  const ask = await engine(catalog);
  const found = await ask(q, 0, pages * PAGE);
  if (token !== renderToken) return;
  draw([], catalog.rubrics);
  $('cats').innerHTML = renderCategories(found.categories, q.category);
  // On a phone the categories are one long row: keep the chosen one in sight.
  const pressed = $('cats').querySelector<HTMLElement>('[aria-pressed=true]');
  if (pressed) $('cats').scrollLeft = pressed.offsetLeft - 60;
  drawTags(q, catalog, found.tags);
  drawReport(found.report);
  status(found.total ? `Новин: ${found.total}` : 'Нічого не знайдено. Спробуй інше слово або прибери тег чи категорію.');
  let count = 0;
  const add = (items: Found['items']) => {
    for (const i of items) shown.set(i.id, i);
    $('list').insertAdjacentHTML('beforeend', items.map((i) => renderItem({ ...i, headline: false, published_at: i.at }, catalog.rubrics, '')).join(''));
    count += items.length;
    pagesShown = Math.ceil(count / PAGE);
    markSaved();
    offerMore(count < found.total ? next : undefined);
  };
  const next = async () => {
    const { items } = await ask(q, count, PAGE);
    if (token === renderToken) add(items);
  };
  add(found.items);
}

// ---------------------------------------------------------------- navigation

function route(): { view: View; id: string } {
  const [, view = 'latest', id = ''] = location.hash.split('?')[0]!.split('/');
  if (view === 'issue' && /^d[\w]+$/.test(id)) return id === latestId ? { view: 'latest', id } : { view, id };
  if (view === 'news' && isNews(id)) return { view, id };
  if (view === 'search') return { view: 'all', id }; // the address before "all news" took search over
  return { view: view === 'archive' || view === 'all' || view === 'saved' || view === 'sql' ? view : 'latest', id: latestId };
}

// Where the reader was on every address of this visit, so that Back returns to the same news.
const visited = new Map<string, { y: number; pages: number; category: string }>();
let address = location.hash;
let followed = false; // a link was pressed, so the address opens from its top

function leave() {
  const category = document.querySelector<HTMLElement>('#cats [aria-pressed=true]')?.dataset.cat ?? 'all';
  visited.set(address, { y: scrollY, pages: pagesShown, category });
  address = location.hash;
  const back = followed ? undefined : visited.get(address);
  followed = false;
  return back ?? { y: 0, pages: 1, category: 'all' };
}

async function show() {
  const token = ++renderToken;
  const back = leave();
  pagesShown = 1;
  const { view, id } = route();
  document.body.dataset.view = view;
  $('title').textContent = TITLES[view];
  for (const t of document.querySelectorAll<HTMLElement>('[data-tab]')) {
    if (t.dataset.tab === (view === 'issue' ? 'archive' : view === 'sql' || view === 'news' ? 'all' : view)) t.setAttribute('aria-current', 'page');
    else t.removeAttribute('aria-current');
  }
  $('search').hidden = view !== 'all';
  $('tags').hidden = true;
  $('engine').hidden = view !== 'all';
  $('sql-page').hidden = view !== 'sql';
  $('answer').innerHTML = '';
  offerMore();
  $('intro').hidden = true;
  $('date').textContent = '';
  $('cats').innerHTML = '';
  $('list').innerHTML = '';
  status('');
  expand(false);
  scrollTo(0, 0);
  try {
    const index = await load<Index>('index.json');
    if (token !== renderToken) return;
    if (view === 'sql') {
      $<HTMLTextAreaElement>('sql-query').value = query().text || QUERIES[0]!.sql;
      if (answered?.address === location.hash) drawTable(answered.table, answered.links);
    } else if (view === 'news') await drawNews(id, token);
    else if (view === 'archive') await drawArchive(index, token, back.pages);
    else if (view === 'all') {
      const { text } = query();
      if ($<HTMLInputElement>('q').value.trim() !== text) $<HTMLInputElement>('q').value = text;
      await drawAll(token, back.pages);
    } else if (view === 'saved') {
      const saved = Object.values(readSaved()).reverse();
      draw(saved, index.rubrics);
      if (!saved.length) status('Тут з’являться новини, які ти збережеш.');
    } else {
      const issue = await load<Issue>(`issues/${id}.json`);
      if (token === renderToken) drawIssue(issue, index.rubrics);
    }
    if (token !== renderToken) return;
    if (view !== 'all' && back.category !== 'all') filter(back.category);
    if (back.y) scrollTo(0, back.y);
  } catch {
    if (token === renderToken) status(OFFLINE);
  }
}

function expand(open: boolean) {
  $('intro').classList.toggle('open', open);
  $('more').setAttribute('aria-expanded', String(open));
  $('more').textContent = open ? 'Згорнути' : 'Головне за випуск повністю';
}

// ---------------------------------------------------------------- actions

function toggleSaved(id: string) {
  const saved = readSaved();
  if (id in saved) delete saved[id];
  else if (shown.has(id)) saved[id] = shown.get(id)!;
  try {
    localStorage.setItem('brekhunets-saved', JSON.stringify(saved));
  } catch {
    status('Браузер не дозволив зберегти новину.');
  }
  markSaved();
}

async function share(button: HTMLElement, id: string) {
  const item = shown.get(id);
  const url = item?.sources[0]?.url;
  if (!item || !url) return;
  try {
    if (navigator.share) await navigator.share({ title: item.title, url });
    else {
      await navigator.clipboard.writeText(url);
      button.textContent = 'Скопійовано';
      setTimeout(() => { button.textContent = 'Поділитися'; }, 2000);
    }
  } catch {
    // The reader closed the share sheet.
  }
}

$('list').addEventListener('click', (e) => {
  const button = (e.target as Element).closest<HTMLElement>('[data-act]');
  const id = button?.closest<HTMLElement>('.item')?.dataset.id;
  if (!button || !id) return;
  if (button.dataset.act === 'save') toggleSaved(id);
  else void share(button, id);
});
$('cats').addEventListener('click', (e) => {
  const button = (e.target as Element).closest<HTMLElement>('[data-cat]');
  if (!button) return;
  if (route().view === 'all') {
    followed = true;
    location.hash = queryUrl({ ...query(), category: button.dataset.cat! });
    return;
  }
  filter(button.dataset.cat!);
  const top = $('feed').getBoundingClientRect().top + scrollY - $('cats').offsetHeight;
  if (scrollY > top) scrollTo(0, Math.max(0, top));
});
$('more').addEventListener('click', () => expand(!$('intro').classList.contains('open')));
$('theme').addEventListener('click', () => {
  const root = document.documentElement;
  const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('brekhunets-theme', root.dataset.theme); } catch { /* the choice lasts for this visit */ }
});
document.addEventListener('click', (e) => {
  const link = (e.target as Element).closest<HTMLAnchorElement>('a[href^="#/"]');
  if (link && link.hash !== location.hash) followed = true;
});
$('all-tags').addEventListener('click', () => {
  const open = $('tags').classList.toggle('open');
  $('all-tags').setAttribute('aria-expanded', String(open));
  $('all-tags').textContent = open ? 'Менше тегів' : 'Усі теги';
});
let typing = 0;
function redrawAll() {
  pagesShown = 1;
  const token = ++renderToken;
  drawAll(token, 1).catch(() => { if (token === renderToken) status(OFFLINE); });
}
function searchTyped() {
  clearTimeout(typing);
  // A search is one step of the history, not a step for every letter.
  history.replaceState(null, '', queryUrl({ ...query(), text: $<HTMLInputElement>('q').value.trim() }));
  address = location.hash;
  redrawAll();
}
$('duck').addEventListener('change', redrawAll);
$('sql-page').addEventListener('submit', (e) => { e.preventDefault(); void runSql(); });
$('sql-query').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void runSql(); }
});
$('sql-ready').addEventListener('click', (e) => {
  const n = (e.target as Element).closest<HTMLElement>('[data-query]')?.dataset.query;
  if (n === undefined) return;
  $<HTMLTextAreaElement>('sql-query').value = QUERIES[Number(n)]!.sql;
  void runSql();
});
$('q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = window.setTimeout(() => { if (route().view === 'all') searchTyped(); }, 200);
});
$('search').addEventListener('submit', (e) => { e.preventDefault(); searchTyped(); $('q').blur(); });

// A Home Screen app stays open for days, so look for a new issue when the reader comes back.
let checked = Date.now();
document.addEventListener('visibilitychange', async () => {
  if (document.hidden || Date.now() - checked < 5 * 60_000) return;
  checked = Date.now();
  try {
    const index: Index = await (await fetch('data/index.json', { cache: 'no-cache' })).json();
    $('fresh').hidden = index.issues[0]?.id === latestId;
  } catch { /* offline: keep showing what is here */ }
});
$('fresh').addEventListener('click', () => { location.hash = ''; location.reload(); });

// A picture that its site does not give leaves no hole. Load errors do not bubble, so listen on the way down.
const dropPicture = (img: Element) => img.closest('.picture')?.remove();
document.addEventListener('error', (e) => { if (e.target instanceof HTMLImageElement) dropPicture(e.target); }, true);
for (const img of document.querySelectorAll<HTMLImageElement>('.picture img')) if (img.complete && !img.naturalWidth) dropPicture(img);

history.scrollRestoration = 'manual';
addEventListener('hashchange', () => void show());
if (route().view === 'latest') {
  // The first screen is already in the page; the data is only needed for saving and sharing.
  markSaved();
  load<Issue>(`issues/${latestId}.json`)
    .then((issue) => { if (!shown.size && route().view === 'latest') for (const i of issue.items) shown.set(i.id, i); })
    .catch(() => {});
} else void show();
