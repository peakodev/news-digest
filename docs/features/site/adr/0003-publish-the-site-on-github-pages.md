---
status: Accepted
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "M"
ticket: ""
---

# 0003 — Publish the site on GitHub Pages

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Nazar, Claude

## Context

ADR 0001 обрав Cloudflare, бо сайт мав бути приватним, а GitHub Pages на особистому акаунті завжди публічний. 2026-12-24 Назар вирішив, що публічність не проблема. До розгортання в Cloudflare не дійшло.

## Decision drivers

- Якнайменше налаштувань і жодних нових секретів.
- $0 понад наявний план GitHub.

## Considered options

1. **GitHub Pages із цього репозиторію** — одне перемикання в налаштуваннях; для приватного репозиторію потрібен план Pro.
2. **GitHub Pages з окремого публічного репозиторію** — працює й на Free, але потрібні другий репозиторій і ключ.
3. **Cloudflare Workers за Access** — вхід через GitHub, але сім кроків налаштування й перенесення DNS усього домену.

## Decision outcome

**Chosen:** Option 1. Workflow `site` збирає сайт із `main` і публікує його. Код і лог лишаються в приватному репозиторії.

## Consequences

**Positive**
- Немає ключів Cloudflare, застосунку OAuth і перенесення DNS: власному домену досить одного запису CNAME.

**Negative**
- Усі випуски, архів і JSON бачить кожен, хто знає адресу. Пошуковим системам сказано не індексувати, але це прохання, а не захист.
- Підсумки пишуться для публічної сторінки, тому не мають називати Читача чи його проєкти.

**Neutral**
- Контракт JSON не змінився. Повернутися до закритого сайту можна тим самим статичним складанням.

## Links

- Spec: [[../spec.md]] (US-01, US-04)
- SAD: [[../sad.md]] §4, §7
- Related ADR: замінює [[0001-host-a-static-site-behind-cloudflare-access]]
