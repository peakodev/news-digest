import {
  categories, esc, issueDate, renderCategories, renderItem, rich,
  type FoundItem, type Index, type Issue, type Item,
} from './feed';

type View = 'latest' | 'archive' | 'search' | 'saved' | 'issue';

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const TITLES: Record<View, string> = {
  latest: 'Останні новини', issue: 'Випуск', archive: 'Архів', search: 'Пошук', saved: 'Збережені',
};
const PAGE = 50;
const latestId = document.body.dataset.latest!;
const shown = new Map<string, Item>();
let renderToken = 0;

// ---------------------------------------------------------------- data

// The site is one page with hash routes, so the data path is relative to it.
const cache = new Map<string, Promise<unknown>>();
function load<T>(path: string): Promise<T> {
  let hit = cache.get(path);
  if (!hit) {
    hit = fetch(`data/${path}`).then((r) => {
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

function drawArchive(index: Index) {
  $('list').innerHTML = index.issues
    .map((i) => `<a class="past" href="#/issue/${esc(i.id)}"><span class="meta"><span>${esc(issueDate(i.created_at))}</span><span>Новин: ${i.count}</span></span><span class="past-text">${rich(i.highlights)}</span></a>`)
    .join('');
}

async function drawSearch(token: number) {
  const query = $<HTMLInputElement>('q').value.trim().toLocaleLowerCase('uk');
  if (query.length < 2) {
    draw([], {});
    return status('');
  }
  const [index, all] = await Promise.all([load<Index>('index.json'), load<{ items: FoundItem[] }>('search.json')]);
  if (token !== renderToken) return;
  const words = query.split(/\s+/);
  const found = all.items.filter((i) => {
    const text = `${i.title} ${i.summary}`.toLocaleLowerCase('uk');
    return words.every((w) => text.includes(w));
  });
  draw(found.slice(0, PAGE), index.rubrics);
  status(!found.length ? 'Нічого не знайдено. Спробуй інше слово.'
    : found.length > PAGE ? `Знайдено ${found.length}, показано найновіші ${PAGE}.` : `Знайдено: ${found.length}`);
}

// ---------------------------------------------------------------- navigation

function route(): { view: View; id: string } {
  const [, view = 'latest', id = ''] = location.hash.split('/');
  if (view === 'issue' && /^d[\w]+$/.test(id)) return id === latestId ? { view: 'latest', id } : { view, id };
  return { view: view === 'archive' || view === 'search' || view === 'saved' ? view : 'latest', id: latestId };
}

async function show() {
  const token = ++renderToken;
  const { view, id } = route();
  document.body.dataset.view = view;
  $('title').textContent = TITLES[view];
  for (const t of document.querySelectorAll<HTMLElement>('[data-tab]')) {
    if (t.dataset.tab === (view === 'issue' ? 'archive' : view)) t.setAttribute('aria-current', 'page');
    else t.removeAttribute('aria-current');
  }
  $('search').hidden = view !== 'search';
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
    if (view === 'archive') drawArchive(index);
    else if (view === 'search') {
      await drawSearch(token);
      $('q').focus();
    } else if (view === 'saved') {
      const saved = Object.values(readSaved()).reverse();
      draw(saved, index.rubrics);
      if (!saved.length) status('Тут з’являться новини, які ти збережеш.');
    } else {
      const issue = await load<Issue>(`issues/${id}.json`);
      if (token === renderToken) drawIssue(issue, index.rubrics);
    }
  } catch {
    if (token === renderToken) status('Не вдалося завантажити. Перевір з’єднання й онови сторінку.');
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
let typing = 0;
$('q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = window.setTimeout(() => {
    const token = ++renderToken;
    drawSearch(token).catch(() => status('Не вдалося завантажити. Перевір з’єднання й онови сторінку.'));
  }, 150);
});
$('search').addEventListener('submit', (e) => { e.preventDefault(); $('q').blur(); });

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

addEventListener('hashchange', () => void show());
if (route().view === 'latest') {
  // The first screen is already in the page; the data is only needed for saving and sharing.
  markSaved();
  load<Issue>(`issues/${latestId}.json`)
    .then((issue) => { if (!shown.size && route().view === 'latest') for (const i of issue.items) shown.set(i.id, i); })
    .catch(() => {});
} else void show();
