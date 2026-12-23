---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-23"
feature_size: "M"
target_surfaces: [web, worker]
---

# Software Architecture Document — site

> **Стан:** 2026-12-23. Описує код із цієї гілки. У Cloudflare сайт ще не розгорнуто.

## 1. Introduction and goals

**Intent.** Після кожного випуску GitHub Actions переносить лог у `main`, перетворює його на JSON, збирає статичний
сайт і викладає його в Cloudflare за входом через GitHub.

**Top-3 quality goals (1-liners; full scenarios in §10):**

1. Приватність: без входу не видно жодного файла з новинами.
2. Самостійність: від випуску до сайту немає ручних кроків.
3. Зручне читання: один сайт для телефона, складаного iPhone Duo, iPad і комп'ютера.

**Stakeholders.**

| Role | Interest | Sign-off owner? |
|---|---|---|
| Читач (Назар) | спокійна стрічка, пошук, збережене | Yes |
| Оператор (Назар) | нуль ручної роботи й рахунків, видимі збої | Yes |

## 2. Constraints

**Technical.**
- GitHub Pages на особистому акаунті не буває приватним: доступ за входом є лише в Enterprise Cloud.
- Запуск випуску пушить тільки у свою гілку `claude/project-thread-*`.
- Пуш із `GITHUB_TOKEN` не запускає інших workflow, тож мердж і збірка живуть в одному.
- Захист Cloudflare Access вмикається в панелі, а не у файлі `wrangler.jsonc`.

**Organisational.**
- Одна людина, без бюджету на сервери.

**Conventions.**
- Конвеєр лишається на Python, сайт на TypeScript. Між ними лише [контракт JSON](./contracts/feed.md).

**Regulatory / external.**
- Формальних вимог немає.

## 3. Context and scope

Межа довіри проходить перед сайтом: Cloudflare Access пускає лише обрані акаунти. Тексти новин походять зі
сторонніх сайтів, тому для сторінки це дані, які треба екранувати.

**External systems (in / out):**

| Actor or system | Type | Interaction |
|---|---|---|
| Читач | Person | читає сайт |
| GitHub Actions | System (external) | мерджить лог, збирає й викладає сайт |
| Cloudflare Workers | System (external) | віддає статичні файли |
| Cloudflare Access | System (external) | перевіряє вхід |
| GitHub OAuth | System (external) | підтверджує, хто входить |

**C4 Context (L1):**

```mermaid
C4Context
    title site — System Context
    Person(reader, "Читач", "читає новини")
    System(site, "Сайт Брехунця", "статична стрічка випусків")
    System_Ext(run, "Запуск випуску", "пушить лог у свою гілку")
    System_Ext(gha, "GitHub Actions", "мердж, збірка, викладання")
    System_Ext(access, "Cloudflare Access", "вхід через GitHub")
    Rel(run, gha, "запускає пушем", "git")
    Rel(gha, site, "викладає", "HTTPS")
    Rel(reader, access, "входить", "HTTPS")
    Rel(access, site, "пропускає дозволених", "HTTPS")
```

## 4. Solution strategy

**Target surfaces:** `web` (сайт) і `worker` (workflow `site`).

**Top strategic choices (the seeds for ADRs):**

1. **Статичний сайт за Cloudflare Access.** Без сервера й власного коду входу. → [ADR 0001](./adr/0001-host-a-static-site-behind-cloudflare-access.md)
2. **`main` оновлює workflow, а не запуск.** Він приймає лише додавання до логу. → [ADR 0002](./adr/0002-let-the-workflow-merge-issues-into-main.md)

## 5. Building block view

```
scripts/export_site.py       лог → JSON
scripts/merge_issue.sh       гілка запуску → main, лише додавання
scripts/deploy_site.sh       викладання, якщо адресу захищено
.github/workflows/site.yml   порядок кроків
site/src/pages/index.astro   сторінка з останнім випуском
site/src/lib/feed.ts         типи контракту й розмітка новини, спільні для збірки та браузера
site/src/lib/app.ts          розділи, фільтр, пошук, збережене
site/public/                 іконки, маніфест, заголовки безпеки
```

**C4 Container (L2):**

```mermaid
C4Container
    title site — Containers
    Person(reader, "Читач")
    Container_Boundary(gha, "GitHub Actions") {
        Container(merge, "log", "bash, git", "worker: переносить випуск у main")
        Container(build, "site", "Python, Astro", "worker: JSON, збірка, викладання")
    }
    Container_Boundary(cf, "Cloudflare") {
        Container(access, "Access", "вхід через GitHub", "перевіряє кожен запит")
        Container(files, "Workers static assets", "HTML, JSON", "web: сторінка й дані")
    }
    ContainerDb(log, "Лог", "Parquet у git", "main")
    Rel(merge, log, "дописує", "git push")
    Rel(build, log, "читає", "DuckDB")
    Rel(build, files, "викладає", "wrangler")
    Rel(reader, access, "відкриває", "HTTPS")
    Rel(access, files, "пропускає", "HTTPS")
```

## 6. Runtime view

### Від випуску до сайту

```mermaid
sequenceDiagram
    participant R as Запуск випуску
    participant L as Крок log
    participant M as main
    participant S as Крок site
    participant C as Cloudflare
    R->>L: push у claude/project-thread-*
    L->>L: перевірити, що є лише додавання до логу
    alt є інші зміни
        L-->>R: помилка, main не змінено
    else лише новий випуск
        L->>M: merge і push
        S->>M: взяти останній main
        S->>S: тести, JSON, збірка
        S->>C: запит без входу до сторінки й даних
        alt Access переспрямовує на вхід
            S->>C: викласти сайт
        else адреса відкрита
            S->>C: викласти порожню сторінку
            S->>S: перевіряти до хвилини, інакше помилка
        end
    end
```

### Читання

```mermaid
sequenceDiagram
    actor U as Читач
    participant A as Access
    participant W as Сайт
    U->>A: відкрити адресу
    A->>U: вхід через GitHub, якщо сеанс минув
    A->>W: пропустити
    W-->>U: сторінка з останнім випуском
    U->>W: архів, інший випуск або пошук
    W-->>U: JSON
```

### Coverage

| Story | Потік | Критерії |
|---|---|---|
| US-01 | Читання | AC-01, AC-02, AC-10 |
| US-02 | Читання | AC-03, AC-04 |
| US-03 | Читання, лише в браузері | AC-05 |
| US-04 | Від випуску до сайту; Читання | AC-06, AC-07 |
| US-05 | Від випуску до сайту | AC-08, AC-09 |

## 7. Deployment view

| Що | Значення | Де живе |
|---|---|---|
| Worker | `brekhunets`, адреса `brekhunets.<акаунт>.workers.dev` | `site/wrangler.jsonc` |
| Власний домен | необов'язковий; його DNS має бути в Cloudflare. Access захищає обидві адреси | змінна репозиторію `SITE_DOMAIN` |
| Запуск | пуш логу в `claude/project-thread-*` або вручну; у PR лише збірка й тести | `.github/workflows/site.yml` |
| Секрети | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | секрети репозиторію |
| Вхід | GitHub, список дозволених адрес пошти | Cloudflare Zero Trust |

Налаштування описано в [README](../../../README.md#сайт). Без секретів сайт збирається й перевіряється, але не викладається.

**Monitoring:** помилка workflow приходить листом від GitHub.

**Scaling thresholds:** на 37 випусках дані займають 1,5 МБ. `search.json` росте з кожним випуском; коли він
перевищить кілька мегабайтів, пошук слід розбити за місяцями або винести на сервер.

## 8. Crosscutting concepts

| Concept | Convention | Where defined |
|---|---|---|
| Escaping | увесь текст і адреси екрануються; посилання лише `http` і `https` | `site/src/lib/feed.ts`, `scripts/export_site.py` |
| Content policy | лише власні скрипти, стилі й дані; індексацію заборонено | `site/public/_headers` |
| Permissions | право писати в `main` має лише крок `log`, ключ Cloudflare лише крок викладання | `.github/workflows/site.yml` |
| Layout | одна колонка до 700 px, далі дві; нижні вкладки на телефоні, бічні на закритому Duo | `site/src/styles/site.css` |
| Time | UTC у даних, `Europe/Kyiv` на екрані | `site/src/lib/feed.ts` |
| Versioning | поле `version` у кожному файлі даних | [`contracts/feed.md`](./contracts/feed.md) |

## 9. Architecture decisions

| # | Title | Status | Section |
|---|---|---|---|
| [0001](./adr/0001-host-a-static-site-behind-cloudflare-access.md) | Host a static site behind Cloudflare Access | Accepted | §4, §7 |
| [0002](./adr/0002-let-the-workflow-merge-issues-into-main.md) | Let the workflow merge issues into main | Accepted | §4, §6 |

## 10. Quality requirements

**QG-1. Приватність**
- **When:** людина без входу відкриває сторінку або файл даних.
- **Then:** вона потрапляє на сторінку входу.
- **How verify:** `scripts/deploy_site.sh` перевіряє це перед кожним викладанням.

**QG-2. Самостійність**
- **When:** запуск пушить випуск.
- **Then:** до 10 хвилин він є в `main` і на сайті.
- **How verify:** час workflow `site`.

**QG-3. Зручне читання**
- **When:** сайт відкрито на екрані від 390 до 1440 px завширшки.
- **Then:** немає горизонтальної прокрутки, усі розділи доступні.
- **How verify:** перегляд на 7 розмірах, див. [план тестів](./test-plan.md).

## 11. Risks and technical debt

| # | Risk / debt | Severity | Mitigation | Owner |
|---|---|---|---|---|
| R-01 | Access вимкнули між збірками: новини відкриті до наступного випуску | Medium | найбільше кілька годин; перевірка перед кожним викладанням | Nazar |
| R-02 | Для пуша GitHub бере workflow із самої гілки. Запуск, якого ввела в оману стаття, міг би змінити workflow і дістати ключ Cloudflare або право на `main` | Medium | ключ обмежено лише Workers одного акаунта; у наступному кроці читання статей іде без права пушити | Nazar |
| R-03 | Збережене живе в браузері: очищення даних його стирає, між пристроями воно не переходить | Low | прийнято до появи застосунку | Nazar |
| R-04 | Інтерфейс перевірено скриптом у браузері, постійного тесту в CI немає | Low | додати, коли сайт почне змінюватися частіше | Nazar |

## 12. Glossary

Повний глосарій: [`CONTEXT.md`](../../../CONTEXT.md).

| Term | Meaning |
|---|---|
| Access | сервіс Cloudflare, що вимагає входу перед сайтом |
| Worker | назва застосунку в Cloudflare; тут він лише віддає файли |
