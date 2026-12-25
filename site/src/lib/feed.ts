// Shared by the build (first screen) and the browser (everything after it).
// Contract: docs/features/site/contracts/feed.md

export interface Source { name: string; url: string }
export interface Tag { id: string; name: string }
export interface Item {
  id: string;
  rubric: string;
  headline: boolean;
  updated: boolean;
  title: string;
  summary: string;
  published_at: string | null;
  image?: string | null;
  /** News saved before tags appeared have none. */
  tags?: Tag[];
  sources: Source[];
}
export interface IssueHead { id: string; created_at: string; highlights: string; count: number }
/** One point of the summary; `news` is the id of its news. */
export interface Point { rubric: string; title: string; text: string; news: string | null }
/** Issues before 2026-12-25 have no points, only `highlights`. */
export interface Issue extends IssueHead { version: number; points: Point[]; items: Item[] }
/** `issues` are the newest ones; `older` is how many files `archive/<n>.json` hold the rest. */
export interface Index { version: number; rubrics: Record<string, string>; issues: IssueHead[]; older: number }
export interface NewsItem extends Item { at: string; issue: string | null }

const ZONE = 'Europe/Kyiv';
const day = new Intl.DateTimeFormat('uk-UA', { timeZone: ZONE, day: 'numeric', month: 'long' });
const longDay = new Intl.DateTimeFormat('uk-UA', { timeZone: ZONE, weekday: 'long', day: 'numeric', month: 'long' });
const clock = new Intl.DateTimeFormat('uk-UA', { timeZone: ZONE, hour: '2-digit', minute: '2-digit' });

const year = new Intl.DateTimeFormat('uk-UA', { timeZone: ZONE, year: 'numeric' });
/** The year is worth its place only when it is not the current one. */
const ofYear = (then: Date) => (year.format(then) === year.format(new Date()) ? '' : ` ${year.format(then)}`);

export const issueDate = (iso: string) => `${longDay.format(new Date(iso))}${ofYear(new Date(iso))}, ${clock.format(new Date(iso))}`;

/** Time for news from the issue's own day, the date otherwise and wherever issues are mixed (no issuedAt). */
export function itemDate(iso: string | null, issuedAt: string): string {
  if (!iso) return '';
  const then = new Date(iso);
  return issuedAt && day.format(then) === day.format(new Date(issuedAt)) ? clock.format(then) : day.format(then) + ofYear(then);
}

const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ESCAPES[c]!);

/** Escaped text where `code` keeps its meaning. */
export const rich = (s: string) => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>');

function discussUrl(item: Item): string {
  const text = [`Обговорімо новину: ${item.title}`, item.summary, ...item.sources.map((s) => s.url)].join('\n\n');
  return `https://claude.ai/code/new?q=${encodeURIComponent(text)}`;
}

export const newsUrl = (id: string) => `#/news/${encodeURIComponent(id)}`;
export const tagUrl = (id: string) => `#/all?tag=${encodeURIComponent(id)}`;

/** The summary: what the issue is about, then its points by category. The most important category goes first. */
export function renderSummary(issue: Issue, rubrics: Record<string, string>): string {
  const groups = new Map<string, Point[]>();
  for (const p of issue.points) groups.set(p.rubric, [...(groups.get(p.rubric) ?? []), p]);
  const point = (p: Point) => {
    const title = rich(p.title.replace(/\.$/, ''));
    return `<li><b>${p.news ? `<a href="${esc(newsUrl(p.news))}">${title}</a>` : title}.</b> ${rich(p.text)}</li>`;
  };
  return (issue.highlights ? `<p class="lead">${rich(issue.highlights)}</p>` : '')
    + [...groups].map(([key, points]) => `<h3>${esc(rubrics[key] ?? key)}</h3>\n<ul>${points.map(point).join('')}</ul>`).join('');
}

/** The editor puts the most telling tags first, so the rest can stay out of the way. */
const TAGS_SHOWN = 5;

/** News text comes from other people's pages, so every value is escaped. */
export function renderItem(item: Item, rubrics: Record<string, string>, issuedAt: string): string {
  const links = item.sources
    .map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a>`)
    .join('');
  const tags = (item.tags ?? []).slice(0, TAGS_SHOWN)
    .map((t) => `<a href="${esc(tagUrl(t.id))}">#${esc(t.name)}</a>`)
    .join('');
  // The picture stays on the source's site. If it does not load, app.ts takes it out.
  const picture = item.image && item.sources[0]
    ? `<a class="picture" href="${esc(item.sources[0].url)}" target="_blank" rel="noopener noreferrer" tabindex="-1" aria-hidden="true"><img src="${esc(item.image)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" /></a>\n`
    : '';
  return `<article class="item${item.headline ? ' item-lead' : ''}" data-id="${esc(item.id)}" data-rubric="${esc(item.rubric)}">
<p class="meta"><span class="rubric">${esc(rubrics[item.rubric] ?? item.rubric)}</span><span>${itemDate(item.published_at, issuedAt)}</span>${item.updated ? '<span>Оновлення</span>' : ''}</p>
${picture}<h2>${rich(item.title)}</h2>
<p class="summary">${rich(item.summary)}</p>
${tags ? `<p class="tags">${tags}</p>\n` : ''}<p class="sources">${links}</p>
<p class="actions"><button type="button" data-act="save" aria-pressed="false"><svg viewBox="0 0 16 18" width="16" height="18" aria-hidden="true"><path d="M2.5 1.5h11v15L8 12.6l-5.5 3.9z"/></svg><span>Зберегти</span></button><button type="button" data-act="share">Поділитися</button><a href="${esc(discussUrl(item))}" target="_blank" rel="noopener noreferrer">Обговорити</a></p>
</article>`;
}

export interface Category { key: string; name: string; count: number }

export function categories(items: Item[], rubrics: Record<string, string>): Category[] {
  const found = Object.entries(rubrics)
    .map(([key, name]) => ({ key, name, count: items.filter((i) => i.rubric === key).length }))
    .filter((c) => c.count > 0);
  return items.length ? [{ key: 'all', name: 'Усі', count: items.length }, ...found] : [];
}

export const renderCategories = (list: Category[], active: string) =>
  list
    .map((c) => `<button type="button" data-cat="${esc(c.key)}" aria-pressed="${c.key === active}"><span>${esc(c.name)}</span><span class="count">${c.count}</span></button>`)
    .join('');
