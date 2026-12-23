---
status: living
updated_at: "2026-12-23"
---

# Roadmap — news-digest

> **A decomposition, not a promise.** Порядок це пріоритет; дат немає, крім історії. Рішення для кожного кроку
> живе в його `docs/features/<slug>/`. Кроки 2–10 запропоновано за результатами дослідження, Назар їх ще не підтвердив.
> Кроки 6–8 мають готові PR, написані до появи SDD, тому власних тек у `docs/features/` у них немає.

## Destination

Читач тричі на день без пропусків і повторів отримує випуск, а систему можна змінювати без страху її зламати.

## Steps

| # | Step | Source | Size | Status |
|---|---|---|:---:|---|
| 1 | Брехунець збирає, відбирає й доставляє випуск → [`digest-pipeline`](./features/digest-pipeline/) | `spec.md` §2 | M | shipped |
| 2 | Єдине місце для стану: запуск завжди бачить останній лог | `sad.md` §11 R-01, R-04 | S | idea |
| 3 | Надійна доставка: досилання з місця обриву, без дублів, сигнал про пропущений слот | `sad.md` §11 R-02, R-03 | S | idea |
| 4 | Автотести критичного шляху | `test-plan.md` AC coverage | S | idea |
| 5 | Цілісність новин: унікальний id, перевірка вибору, вектор на версію | `sad.md` §11 R-05, R-06 | S | idea |
| 6 | Назва «Брехунець» у випуску (PR #3) | `sad.md` §3 | XS | building |
| 7 | Анонс наступного випуску (PR #4) | `spec.md` §4 US-01 | XS | building |
| 8 | Обговорити новину з Claude (PR #6) | `spec.md` §3 | S | building |
| 9 | Читання статей без доступу до секретів | `sad.md` §11 R-07 | S | idea |
| 10 | Дешевший запуск → see [Not yet specified](#not-yet-specified) | `spec.md` §8 Q-01 | fog | idea |

## Not yet specified

| Area | What we'd have to learn | Blocks | How it gets sharpened |
|---|---|:---:|---|
| Вартість запуску | яка межа прийнятна і що саме найдорожче після PR #5 | 10 | відповідь на Q-01 і новий замір кількох запусків |

## Out of scope

- Інші читачі й підписки — система особиста.
- Миттєві сповіщення про новини — три слоти достатні.

## Open decisions

| # | Question | Type | Owner | Blocks |
|---|---|:---:|:---:|:---:|
| D1 | Де жити актуальному стану логу: `main`, окрема гілка даних чи зовнішнє сховище? | grilling | human | 2 |
| D2 | Чи надсилати повідомлення про пропущений слот? | grilling | human | 3 |
| D3 | Чи мерджити PR #3, #4 і #6? | grilling | human | 6 |
| D4 | Чи може планувальник повторити невдалий запуск сам? | research | agent | 3 |

## Decisions so far

- Лог це незмінні файли в репозиторії → [`ADR 0001`](./features/digest-pipeline/adr/0001-store-the-log-as-append-only-parquet-in-git.md)
- Скрипт виконує механіку, агент відбирає → [`ADR 0002`](./features/digest-pipeline/adr/0002-split-mechanics-to-a-script-and-judgment-to-an-agent.md)
- Випуск проводить запланована сесія → [`ADR 0003`](./features/digest-pipeline/adr/0003-run-as-scheduled-claude-code-sessions.md)
- Повтори: адреса, потім підказка за змістом → [`ADR 0004`](./features/digest-pipeline/adr/0004-deduplicate-by-url-then-by-embedding-hints.md)
- Одна новина це одне повідомлення → [`ADR 0005`](./features/digest-pipeline/adr/0005-send-one-telegram-message-per-item.md)

## Dependency graph

```mermaid
flowchart LR
  s1["1 · випуск"] -->|потрібен працюючий лог| s2["2 · стан"]
  s1 -->|потрібна доставка| s3["3 · доставка"]
  s1 -->|є що перевіряти| s4["4 · тести"]
  s1 -->|змінює вступ випуску| s6["6 · назва"]
  s1 -->|змінює кінець випуску| s7["7 · анонс"]
  s1 -->|кнопки під новиною| s8["8 · обговорення"]
  s1 -->|потрібне читання статей| s9["9 · секрети"]
  s4 -->|зміна id потребує захисту тестами| s5["5 · цілісність"]
```

## Execution path

Майже весь код в одному файлі, тож паралельно йде лише те, що чіпає різні місця.

| Wave | Steps | Zone per step (why parallel-safe) | Unlocks |
|:---:|---|---|---|
| 1 | 1 | `scripts/nd.py` | решту |
| 2 | 2 ∥ 4 ∥ 6 | 2: `CLAUDE.md` · 4: `tests/` (new) · 6: `scripts/nd.py`, вступ | 5 |
| 3 | 7 | `scripts/nd.py`, кінець випуску | |
| 4 | 8 | `scripts/nd.py`, повідомлення новини | |
| 5 | 3 | `scripts/nd.py`, надсилання | |
| 6 | 5 ∥ 9 | 5: `scripts/nd.py`, запис · 9: `CLAUDE.md` | |

## Shipped

| Step | Shipped | Link |
|---|---|---|
| Перша версія конвеєра | 2026-12-08 | коміт `f1ffa06` |
| Новий вигляд випуску | 2026-12-08 | PR #1 |
| Кожна новина окремим повідомленням | 2026-12-09 | PR #2 |
| Менша витрата токенів | 2026-12-13 | PR #5 |
