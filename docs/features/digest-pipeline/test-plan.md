---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-23"
feature_size: "M"
---

# Test plan — digest-pipeline

> **Знімок:** 2026-12-23, коміт `2425a10`. Автоматичних тестів у репозиторії немає. Це план того, що має захищати наявну поведінку.

Конвеєр має зібрати нове, записати вибір без втрат, доставити випуск один раз і зберегти історію.

## Levels

| Level | Scope | Strategy (generic — no tool names) |
|---|---|---|
| Unit | канонічна адреса, посилання зі сторінки, рендер, довжина повідомлення | у пам'яті |
| Integration | збір, запис, пошук проти справжнього логу | тимчасова тека зі справжніми файлами логу |
| Contract | файли між Редактором і скриптом, запити до каналу доставки | звірка форми з `contracts/cli.md` |
| E2E | повний випуск від збору до доставки | локальні джерела й підставний канал доставки |
| Load | <!-- N/A: no numeric NFR --> | |

## AC coverage

| AC (spec.md §5) | Test name (intent-based) | Level | Expected outcome |
|---|---|---|---|
| AC-01 | full issue is delivered and logged | e2e | summary з пунктами й посилання на сайт, доставку записано; вигляд, поділ довгого summary й очікування сайту: автотест |
| AC-02 | interrupted delivery is recorded with its reason | integration | часткова доставка з причиною, команда повідомляє про збій |
| AC-03 | delivery without channel access sends nothing | integration | нічого не надіслано, недоставлений випуск записано |
| AC-04 | known address is not offered again | integration | адреси немає серед кандидатів |
| AC-05 | candidate about a known event carries similar items | integration | до трьох схожих новин за 14 днів |
| AC-06 | update keeps history and is marked | integration | дві версії в лозі, позначка у випуску |
| AC-07 | item without links is rejected | integration | новини немає в лозі, є попередження |
| AC-08 | unknown rubric falls back to tech | integration | рубрика технологій, є попередження |
| AC-09 | rejected candidate is logged and not offered again | integration | відмова з причиною, адреси немає серед кандидатів |
| AC-10 | search ranks matching items | integration | потрібна новина серед перших |
| AC-11 | unavailable source does not stop the run | integration | решту джерел зібрано, збій записано |
| AC-12 | titles are given when similarity is unavailable | integration | заголовки за чотири дні |
| AC-13 | preview leaves the delivery log unchanged | integration | текст показано, записів доставки не додалося |
| AC-14 | status lists failing sources with a reason | integration | джерело й остання причина |

## Edge cases / error paths

- повторна команда доставки → expected: випуск не дублюється. **Зараз дублюється** (SAD R-03)
- дві новини за день зі спільною першою адресою → expected: два різні id. **Зараз збігаються** (SAD R-05)
- нова колонка схеми без файлів із нею → expected: старі рядки читаються з порожнім значенням. **Зараз читання падає**
- збір зі старого клону → expected: попередження про застарілий стан. **Зараз мовчить** (SAD R-01)
- перше читання сторінки → expected: посилання запам'ятовано, кандидатів немає
- розмітка в заголовку статті → expected: показано як звичайний текст
- порожній вибір → expected: не замінює архів справжнього випуску. **У межах тієї самої хвилини замінює**

## Test data

- Seed strategy: малі фабрики запусків, новин і випусків за `data-model.md`, адреси лише в домені `example.test`.
- Integration dependency: справжні файли логу в тимчасовій теці. Базу не підміняти.
- Cleanup boundary: per-test. Тест ніколи не пише в `data/` репозиторію й не читає справжніх даних доступу.

## NFR validation (load)

<!-- N/A: no numeric NFR -->

Числа в spec §6 це регулярність і обсяг, їх перевіряють запити до логу, а не навантаження.

## CI placement

- On every PR: unit, contract, integration без моделі векторів.
- On schedule / pre-release: e2e й тести, яким потрібна модель.

## Ручна перевірка 2026-12-23

Запущено на копії `2425a10` без даних доступу до чату.

| Критерій | Результат |
|---|---|
| AC-02 | підставний обрив на третьому повідомленні: надіслано 2, помилку повернуто |
| AC-03, AC-05, AC-07, AC-08, AC-11, AC-12, AC-13, AC-14 | працюють як описано |
| AC-04 | жива стрічка: 0 кандидатів із відомими адресами |
| AC-06 | версії 1 і 2 в лозі |
| AC-09 | подію відмови записано; повторний збір не перевірявся |
| AC-10 | запит «Grafana»: потрібна новина друга |
| AC-01 | не запускалося; підтверджено записами доставок у лозі |
