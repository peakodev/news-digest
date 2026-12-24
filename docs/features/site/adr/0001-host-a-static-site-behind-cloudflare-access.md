---
status: Superseded
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "M"
ticket: ""
---

# 0001 — Host a static site behind Cloudflare Access

- **Status:** Superseded by [[0003-publish-the-site-on-github-pages]]
- **Date:** 2026-12-23
- **Deciders:** Nazar, Claude

## Context

Сайт має бачити лише Читач, а згодом, можливо, ще кілька людей. Він оновлюється тричі на день і не приймає даних від читачів. Початкова ідея була GitHub Pages.

## Decision drivers

- Вхід акаунтом GitHub без власного коду безпеки (spec AC-06).
- $0 на місяць і жодного сервера (spec §6).
- Ті самі дані має читати майбутній застосунок.

## Considered options

1. **Статичний сайт у Cloudflare Workers за Access** — вхід через GitHub дає Cloudflare, до 50 людей безкоштовно.
2. **GitHub Pages** — найпростіше викладання, але на особистому акаунті такий сайт публічний.
3. **Сервер із входом і базою** — найгнучкіше, але треба писати й підтримувати вхід.

## Decision outcome

**Chosen:** Option 1. Python готує JSON, Astro збирає з нього сторінку, Cloudflare віддає файли після входу.

## Consequences

**Positive**
- Захист стоїть перед усіма файлами, зокрема перед JSON.
- Застосунок прочитає ті самі дані за тим самим контрактом.

**Negative**
- Access вмикається руками в панелі, тому викладання щоразу перевіряє захист.
- Потрібні акаунт Cloudflare і застосунок OAuth у GitHub.

**Neutral**
- Перенести сайт на інший хостинг легко: це тека зі статичними файлами.

## Links

- Spec: [[../spec.md]] (US-01, US-04)
- SAD: [[../sad.md]] §4, §7
- Related ADR: [[0002-let-the-workflow-merge-issues-into-main]]
