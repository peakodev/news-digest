---
status: Accepted
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "S"
ticket: ""
---

# 0001 — Run the digest in GitHub Actions with separate jobs

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Nazar, Claude

## Context

Заплановані сесії працюють, але їхній розклад і модель не версіонуються, агент має всі секрети, а після обриву доставку треба досилати вручну. Замінює ADR 0003 із digest-pipeline після ввімкнення.

## Decision drivers

- Агент не має секретів доставки й права пушити (spec AC-04).
- Повтор після збою не дублює повідомлень (spec AC-02).
- Без окремого рахунку за API.

## Considered options

1. **Окремі кроки workflow, `claude` лише у відборі** — `collect`, `edit`, `record`, `send`, `site`.
2. **`claude-code-action` на весь випуск** — менше коду, але агент знову має всі секрети й токен GitHub.
3. **Залишити заплановану сесію** — нічого не міняти, але лишити й названі проблеми.

## Decision outcome

**Chosen:** Option 1. Агент отримує файл кандидатів і повертає JSON за `config/selection.schema.json`. Решту роблять скрипти.

## Consequences

**Positive**
- Випуск записано в `main` до надсилання, тому збій доставки його не губить.
- Крок `send` можна повторити окремо.

**Negative**
- GitHub може запізнити або пропустити запуск за розкладом.
- Токен підписки діє рік, потім його треба оновити.
- Агент не бачить логу через SQL, лише файли архіву.

**Neutral**
- `nd.py` і правила в `CLAUDE.md` спільні з ручним запуском у сесії Claude.

## Links

- Spec: [[../spec.md]] (US-01, US-02)
- Related ADR: digest-pipeline [[../../digest-pipeline/adr/0003-run-as-scheduled-claude-code-sessions]]
