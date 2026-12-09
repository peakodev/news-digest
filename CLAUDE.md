# news-digest: інструкція для запуску дайджесту

Цей репозиторій містить особистий дайджест новин Назара і **append-only лог усіх новин** (Parquet + DuckDB).
Відповідай і пиши дайджест **українською**, технічні терміни й назви англійською.

## Правила
- `data/` лише доповнюється. Ніколи не редагуй і не видаляй Parquet-файли; виправлення = нова версія item через `ingest` з `update_of`.
- Не вигадуй новин і посилань: кожен item має реальні URL, які ти бачив у кандидатах, на сторінці або в результатах пошуку.
- Токен Telegram береться лише зі змінних середовища; ніколи не друкуй його й не коміть.

## Запуск випуску (3 рази на день: 08:00, 13:00, 19:00 за Києвом, щодня)
1. `pip install -q -r requirements.txt`
2. `python scripts/nd.py collect` створює `run/candidates.json`:
   - `candidates`: нові записи з RSS (без URL, що вже траплялися раніше);
   - `page_sources`: сторінки без RSS. Переглянь кожну через WebFetch і візьми записи, новіші за `since`;
   - `recent_items`: новини за останні 4 дні, для дедуплікації на рівні подій;
   - `failed_sources`: недоступні фіди. Не зупиняйся, компенсуй вебпошуком.
3. Доповни вебпошуком (WebSearch, mode "standard", кілька запитів паралельно) за період з `since`:
   нові моделі і релізи, Claude Code / Codex / агентні харнеси, критичні вразливості, квантові обчислення,
   робототехніка і дрони, великі наукові/математичні результати, українські тех/оборонтех новини.
4. Відбери і згрупуй згідно з `config/profile.md`:
   - одна подія з кількох джерел = один item з кількома URL;
   - подія вже є в `recent_items` і нового суттєвого немає: у `skipped` з `duplicate_of`; є суттєве оновлення: item з `update_of: <item_id>`;
   - нерелевантне: у `skipped` з `reason`;
   - 15–20 items у випуску (`include_in_digest: true`), 3–5 з них `headline: true`; решту релевантних теж логуй з `include_in_digest: false`.
5. Запиши `run/selection.json` (формат нижче) і виконай `python scripts/nd.py ingest run/selection.json`.
6. `python scripts/nd.py send` (код виходу 3 означає, що Telegram ще не налаштований; тоді просто повідом про це).
7. `python scripts/nd.py embed || true` (семантичні вектори; якщо модель не завантажилась, не зупиняйся).
8. `git add -A && git commit -m "digest <run_id>" && git push`.
9. Коротко звітуй: скільки кандидатів, скільки items, які фіди впали, чи доставлено.

### Формат `run/selection.json`
```json
{
  "run_id": "<з candidates.json>",
  "highlights_uk": "Абзац на 3–5 речень про головне за цей випуск.",
  "items": [
    {
      "rubric": "models|agents|robotics|quantum|security|science|tech|ukraine",
      "headline": true,
      "importance": 5,
      "title_uk": "Короткий заголовок українською",
      "title_orig": "Original title",
      "summary_uk": "2–3 речення: що сталося і чому це важливо для Назара.",
      "tags": ["llm", "benchmark"],
      "entities": ["Anthropic", "Claude"],
      "urls": ["https://першоджерело", "https://друге-джерело"],
      "source_ids": ["anthropic-news"],
      "published_at": "2026-12-08T10:00:00Z",
      "related": ["n20261207-abc123"],
      "update_of": null,
      "include_in_digest": true
    }
  ],
  "skipped": [
    {"url": "https://...", "reason": "duplicate", "duplicate_of": "n20261208-abc123"},
    {"url": "https://...", "reason": "irrelevant: funding round"}
  ]
}
```

## Запити до логу (для розмов з Назаром)
- `python scripts/nd.py search "логічні кубіти"`: пошук (BM25, а з ембедингами гібридний).
- `python scripts/nd.py sql "SELECT rubric, count(*) FROM current_items GROUP BY 1"`: довільний SQL.
- `python scripts/nd.py preview [--digest ID] [--style messages|cards|list] [--send]`: перерендерити минулий випуск поточним Telegram-макетом (з `--send` надсилає тест, у `deliveries` не логується).
- `python scripts/nd.py export-db news.duckdb`: локальна база для DuckDB CLI / `duckdb -ui`.
- Таблиці й view описані в `schema/tables.sql` (найзручніші `current_items` і `item_overview`).
