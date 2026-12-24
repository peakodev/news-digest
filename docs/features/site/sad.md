---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "M"
target_surfaces: [web, worker]
---

# Software Architecture Document — site

> **Стан:** 2026-12-24. Описує код із цієї гілки. Сайт чекає на ввімкнення GitHub Pages.

## 1. Introduction and goals

**Intent.** Після кожного випуску GitHub Actions переносить лог у `main`, перетворює його на JSON, збирає статичний
сайт і публікує його на GitHub Pages.

**Top-3 quality goals (1-liners; full scenarios in §10):**

1. Без зайвого: публікуються лише відібрані новини, а код, лог і профіль лишаються приватними.
2. Самостійність: від випуску до сайту немає ручних кроків.
3. Зручне читання: один сайт для телефона, складаного iPhone Duo, iPad і комп'ютера.

**Stakeholders.**

| Role | Interest | Sign-off owner? |
|---|---|---|
| Читач (Назар) | спокійна стрічка, пошук, збережене | Yes |
| Оператор (Назар) | нуль ручної роботи й рахунків, видимі збої | Yes |

## 2. Constraints

**Technical.**
- GitHub Pages на особистому акаунті завжди публічний; для приватного репозиторію потрібен план Pro.
- Публікувати на Pages може лише запуск із `main`.
- Запуск випуску пушить тільки у свою гілку `claude/project-thread-*`.
- Пуш із `GITHUB_TOKEN` не запускає інших workflow, тож після мерджу збірка стартує окремою командою.

**Organisational.**
- Одна людина, без бюджету на сервери.

**Conventions.**
- Конвеєр лишається на Python, сайт на TypeScript. Між ними лише [контракт JSON](./contracts/feed.md).

**Regulatory / external.**
- Формальних вимог немає.

## 3. Context and scope

Сайт відкритий усім і нічого не приймає від відвідувачів. Тексти новин походять зі
сторонніх сайтів, тому для сторінки це дані, які треба екранувати.

**External systems (in / out):**

| Actor or system | Type | Interaction |
|---|---|---|
| Читач | Person | читає сайт |
| GitHub Actions | System (external) | мерджить лог, збирає й викладає сайт |
| GitHub Pages | System (external) | віддає статичні файли |

**C4 Context (L1):**

```mermaid
C4Context
    title site — System Context
    Person(reader, "Читач", "читає новини")
    System(site, "Сайт Брехунця", "статична стрічка випусків")
    System_Ext(run, "Запуск випуску", "пушить лог у свою гілку")
    System_Ext(gha, "GitHub Actions", "мердж, збірка, викладання")
    Rel(run, gha, "запускає пушем", "git")
    Rel(gha, site, "викладає", "HTTPS")
    Rel(reader, site, "читає", "HTTPS")
```

## 4. Solution strategy

**Target surfaces:** `web` (сайт) і `worker` (workflow `site`).

**Top strategic choices (the seeds for ADRs):**

1. **Статичний публічний сайт на GitHub Pages.** Без сервера, входу й нових секретів. → [ADR 0003](./adr/0003-publish-the-site-on-github-pages.md)
2. **`main` оновлює workflow, а не запуск.** Він приймає лише додавання до логу. → [ADR 0002](./adr/0002-let-the-workflow-merge-issues-into-main.md)

## 5. Building block view

```
scripts/export_site.py       лог → JSON
scripts/merge_issue.sh       гілка запуску → main, лише додавання
.github/workflows/site.yml   порядок кроків
site/src/pages/index.astro   сторінка з останнім випуском
site/src/lib/news.ts         «Усі новини»: фільтр і пошук по малих файлах
site/src/lib/duck.ts         те саме через DuckDB-WASM, за вибором
scripts/tags.py              теги за словником config/tags.toml
site/src/lib/feed.ts         типи контракту й розмітка новини, спільні для збірки та браузера
site/src/lib/app.ts          розділи, фільтр, пошук, збережене
site/public/                 іконки, маніфест, вибір теми
```

**C4 Container (L2):**

```mermaid
C4Container
    title site — Containers
    Person(reader, "Читач")
    Container_Boundary(gha, "GitHub Actions") {
        Container(merge, "log", "bash, git", "worker: переносить випуск у main")
        Container(build, "build і publish", "Python, Astro", "worker: JSON, збірка, публікація")
    }
    Container(files, "GitHub Pages", "HTML, JSON", "web: сторінка й дані")
    ContainerDb(log, "Лог", "Parquet у git", "main")
    Rel(merge, log, "дописує", "git push")
    Rel(build, log, "читає", "DuckDB")
    Rel(merge, build, "запускає", "workflow_dispatch")
    Rel(build, files, "публікує", "deploy-pages")
    Rel(reader, files, "читає", "HTTPS")
```

## 6. Runtime view

### Від випуску до сайту

```mermaid
sequenceDiagram
    participant R as Запуск випуску
    participant L as Крок log
    participant M as main
    participant S as Кроки build і publish
    participant C as GitHub Pages
    R->>L: push у claude/project-thread-*
    L->>L: перевірити, що є лише додавання до логу
    alt є інші зміни
        L-->>R: помилка, main не змінено
    else лише новий випуск
        L->>M: merge і push
        L->>S: запустити збірку з main
        S->>S: тести, JSON, збірка
        alt Pages увімкнено
            S->>C: опублікувати
        else Pages вимкнено
            S->>S: завершити з порадою
        end
    end
```

### Читання

```mermaid
sequenceDiagram
    actor U as Читач
    participant W as Сайт
    U->>W: відкрити адресу
    W-->>U: сторінка з останнім випуском
    U->>W: архів, інший випуск або пошук
    W-->>U: JSON
```

### Coverage

| Story | Потік | Критерії |
|---|---|---|
| US-01 | Читання | AC-01, AC-02, AC-10, AC-11 |
| US-02 | Читання | AC-03, AC-04 |
| US-03 | Читання, лише в браузері | AC-05 |
| US-04 | Від випуску до сайту; Читання | AC-06, AC-07 |
| US-05 | Від випуску до сайту | AC-08, AC-09 |

## 7. Deployment view

| Що | Значення | Де живе |
|---|---|---|
| Адреса | `peakodev.github.io/news-digest/` або власний домен | Settings → Pages |
| Власний домен | необов'язковий; один запис CNAME на `peakodev.github.io` | Settings → Pages і DNS |
| Запуск | пуш логу в `claude/project-thread-*`, workflow `digest` або вручну; у PR лише збірка й тести | `.github/workflows/site.yml` |
| Секрети | немає | |

Налаштування описано в [README](../../../README.md#сайт). Без ввімкненого Pages сайт збирається й перевіряється, але не публікується.

**Monitoring:** помилка workflow приходить листом від GitHub.

**Scaling thresholds:** росте лише `catalog.json`: 9 КБ на 842 новини і 32 КБ на 10 000 (стиснено, лог збільшено штучно).
Найбільший файл покажчика слів за 10 000 новин має 44 КБ. Решта частин не росте. → [ADR 0004](./adr/0004-split-all-news-into-small-files.md)

## 8. Crosscutting concepts

| Concept | Convention | Where defined |
|---|---|---|
| Escaping | увесь текст і адреси екрануються; посилання лише `http` і `https` | `site/src/lib/feed.ts`, `scripts/export_site.py` |
| Content policy | лише власні скрипти, стилі й дані; картинки з будь-якого `https`; прохання не індексувати | `site/src/pages/*.astro` |
| Permissions | право писати в `main` має лише крок `log`, право на Pages лише крок `publish` | `.github/workflows/site.yml` |
| Pictures | адресу `og:image` статті шукає `nd.py images` і дописує в `item_images`; сам файл не копіюється, браузер бере його в джерела без referrer; картинку, спільну для трьох і більше новин, вважаємо логотипом | `scripts/nd.py`, `scripts/export_site.py` |
| Layout | одна колонка до 700 px, далі дві; нижні вкладки на телефоні, бічні на закритому Duo | `site/src/styles/site.css` |
| Time | UTC у даних, `Europe/Kyiv` на екрані | `site/src/lib/feed.ts` |
| Versioning | поле `version` у кожному файлі даних | [`contracts/feed.md`](./contracts/feed.md) |

## 9. Architecture decisions

| # | Title | Status | Section |
|---|---|---|---|
| [0001](./adr/0001-host-a-static-site-behind-cloudflare-access.md) | Host a static site behind Cloudflare Access | Superseded | |
| [0002](./adr/0002-let-the-workflow-merge-issues-into-main.md) | Let the workflow merge issues into main | Accepted | §4, §6 |
| [0003](./adr/0003-publish-the-site-on-github-pages.md) | Publish the site on GitHub Pages | Accepted | §4, §7 |

## 10. Quality requirements

**QG-1. Без зайвого**
- **When:** сайт публікується.
- **Then:** у ньому лише відібрані новини: без відхилених кандидатів, сирих записів, профілю й коду.
- **How verify:** автотести `tests/test_export_site.py` і перегляд `site/dist`.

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
| R-01 | У публічний підсумок потрапляє особисте про Читача | Medium | правило в `CLAUDE.md` не називати його й не описувати його проєктів; автоматичної перевірки немає | Nazar |
| R-02 | Для пуша GitHub бере workflow із самої гілки. Запуск, якого ввела в оману стаття, міг би змінити workflow і дістати право на `main` | Medium | у workflow `digest` читання статей іде без права пушити | Nazar |
| R-03 | Збережене живе в браузері: очищення даних його стирає, між пристроями воно не переходить | Low | прийнято до появи застосунку | Nazar |
| R-04 | Інтерфейс перевірено скриптом у браузері, постійного тесту в CI немає | Low | додати, коли сайт почне змінюватися частіше | Nazar |

## 12. Glossary

Повний глосарій: [`CONTEXT.md`](../../../CONTEXT.md).

| Term | Meaning |
|---|---|
| Pages | сервіс GitHub, що віддає статичний сайт |
