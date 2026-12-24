---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "M"
---

# Test plan — site

> **Стан:** 2026-12-23. Автотести в `tests/` запускаються перед кожною збіркою.

## Levels

| Level | Scope | Strategy (generic — no tool names) |
|---|---|---|
| Integration | експорт логу, мердж випуску | справжні файли логу й справжній git у тимчасовій теці |
| Contract | форма JSON | перевірка типів під час збірки сайту |
| E2E | розділи й розміри екранів | зібраний сайт у браузері, вручну |

## AC coverage

| AC (spec.md §5) | Test name (intent-based) | Level | Стан |
|---|---|---|---|
| AC-01 | latest issue is shown in order | e2e | перевірено вручну |
| AC-02 | an issue shows the item as it was sent | integration | автотест |
| AC-03 | a category leaves only its items | e2e | перевірено вручну |
| AC-04 | search finds a word or says nothing was found | e2e | перевірено вручну |
| AC-12 | filters combine and both engines agree | integration, e2e | дані: автотест; 11 запитів у браузері однакові для обох способів |
| AC-13 | back returns to the same place | e2e | перевірено в браузері |
| AC-14 | the vocabulary retags old news | integration | автотест |
| AC-16, AC-17 | a query gives a table or an explanation | e2e | 6 готових і 8 власних запитів у браузері |
| AC-18, AC-19 | an answer leads to the news and Back returns to it | integration, e2e | порядок id: автотест; переходи, повернення й невідома адреса: у браузері |
| AC-15 | without DuckDB the list still appears | e2e | перевірено в браузері |
| AC-05 | a saved item survives a reload | e2e | перевірено вручну |
| AC-06 | only edited news are published | integration | експорт бере лише таблицю `items`, автотест; вміст складання переглянуто |
| AC-07 | without Pages the site is built and not published | e2e | перший запуск у `main` |
| AC-08 | an issue reaches main | integration | автотест; мердж перевірено й на справжньому лозі |
| AC-09 | anything more than an issue is refused | integration | автотест |
| AC-10 | failed loading asks to reload | e2e | перевірено вручну |
| AC-11 | a missing picture leaves no hole | integration, e2e | пошук картинки й відсів логотипів: автотест; у браузері перевірено вручну |

## Edge cases / error paths

- два випуски від однієї точки → expected: обидва в `main` (автотест)
- гілка з кодом без новин → expected: `main` не змінюється (автотест)
- посилання з іншою схемою, ніж http → expected: його немає в JSON (автотест)
- сайт живе в `/news-digest/` або в корені домену → expected: усі файли знайдено (перевірено вручну)

## Test data

- Integration dependency: файли логу в тимчасовій теці. Тест не пише в `data/` репозиторію.

## NFR validation (load)

<!-- N/A: no numeric NFR -->

## CI placement

- Перед кожною збіркою: integration і contract.
- Вручну після зміни вигляду: e2e.

## Ручна перевірка 2026-12-23

Зібраний сайт із 37 випусками, 7 розмірів: 390×844, 466×678, 669×951, 951×669, 834×1194, 1194×834, 1440×900.
Горизонтальної прокрутки й помилок у консолі немає, світла й темна теми працюють.
