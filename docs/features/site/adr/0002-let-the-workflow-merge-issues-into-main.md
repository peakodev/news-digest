---
status: Accepted
owner: "Nazar"
reviewers: []
updated_at: "2026-12-23"
feature_size: "M"
ticket: ""
---

# 0002 — Let the workflow merge issues into main

- **Status:** Accepted
- **Date:** 2026-12-23
- **Deciders:** Nazar, Claude

## Context

Запуск випуску може пушити лише у свою гілку, тому `main` відстає: на 2026-12-23 на 9 комітів. Наступний запуск бачить старий лог і пропонує вже оброблене (digest-pipeline SAD R-01). Сайту теж потрібне одне місце з актуальним логом.

## Decision drivers

- `main` завжди містить увесь лог (spec AC-08).
- `data/` лише доповнюється (spec AC-09).
- Код потрапляє в `main` тільки через PR, який мерджить Читач.

## Considered options

1. **Workflow мерджить гілку запуску, якщо в ній лише новий випуск** — без ручних дій, із технічною перевіркою.
2. **Дозволити запуску пушити в `main`** — коротший шлях, але агент, що читає сторонні сайти, міг би змінити будь-що.
3. **Окрема гілка даних** — чистий поділ, але кожен запуск і запит має знати про дві гілки.

## Decision outcome

**Chosen:** Option 1. `scripts/merge_issue.sh` приймає лише нові файли в `data/` і нові або оновлені в `digests/`. Решту відхиляє з помилкою.

## Consequences

**Positive**
- Свіжий клон `main` бачить останній лог.
- Правило «лише доповнюється» перевіряє машина, а не тільки інструкція.

**Negative**
- Workflow має право писати в `main`. Залишковий ризик описано в SAD R-02.
- Якщо workflow впав, `main` знову відстає до ручного повтору.

**Neutral**
- Коли запуск переїде в GitHub Actions, перевірка лишиться корисною між читанням статей і записом.

## Links

- Spec: [[../spec.md]] (US-05)
- SAD: [[../sad.md]] §6, §11
- Related ADR: [[0001-host-a-static-site-behind-cloudflare-access]]
