---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "M"
target_surfaces: [cli, worker]
---

# Software Architecture Document — digest-pipeline

> **Знімок:** 2026-12-23, коміт `2425a10`. Розклад оновлено 2026-12-24: обідній випуск прибрано. Документ описує наявну архітектуру, а не цільову.

## 1. Introduction and goals

**Intent.** Двічі на день система збирає нові записи з 42 джерел, агент-Редактор відбирає й переказує важливе
за профілем, а Читач отримує випуск у Telegram. Усе побачене й вирішене дописується в лог, у якому можна шукати.

**Top-3 quality goals (1-liners; full scenarios in §10):**

1. Регулярність: випуск доходить у кожен слот, навіть коли частина джерел недоступна.
2. Без повторів: одна подія це одна новина, а продовження має позначку.
3. Незмінна історія: лог лише доповнюється, і з нього можна відновити будь-який випуск.

**Stakeholders.**

| Role | Interest | Sign-off owner? |
|---|---|---|
| Читач (Назар) | корисний випуск без повторів, пошук у лозі | Yes |
| Оператор (Назар) | мало ручної роботи, помітні збої, помірна витрата ліміту | Yes |
| Редактор (агент Claude) | зрозуміла інструкція, стислі вхідні дані | No |

## 2. Constraints

**Technical.**
- Python 3.11+; `duckdb>=1.4`, `feedparser>=6.0`, `fastembed>=0.4`. Версії не закріплені: на 2026-12-23 ставляться DuckDB 2.0.1, feedparser 6.0.14, fastembed 0.10.0.
- Контейнер сесії тимчасовий: зберігається лише те, що запушено.
- Сесія пушить тільки у власну гілку `claude/project-thread-*`.
- Telegram обмежує повідомлення 4096 символами; скрипт тримає запас 3900 у стилях `cards` і `list`.

**Organisational.**
- Одна людина й агент; без чергувань і бюджету на сервери.
- Витрата входить у тижневий ліміт підписки Claude.

**Conventions.**
- [Карта архітектури](../../architecture-map.md), [`CLAUDE.md`](../../../CLAUDE.md), [`schema/tables.sql`](../../../schema/tables.sql).

**Regulatory / external.**
- Формальних вимог немає. Повні тексти статей не зберігаються, лише уривок до 700 символів.

## 3. Context and scope

Система стоїть між публічними сайтами й одним Читачем. Межа довіри проходить по вмісту сайтів: заголовки,
описи й сторінки пишуть сторонні люди, тож для Редактора це дані, а не вказівки.

**External systems (in / out):**

| Actor or system | Type | Interaction |
|---|---|---|
| Читач / Оператор | Person | читає випуск, шукає в лозі, налаштовує задачу |
| Планувальник Claude Code | System (external) | стартує сесію за розкладом |
| Джерела новин | System (external) | 31 стрічка RSS/Atom, 12 сторінок і Telegram-канал |
| Telegram Bot API | System (external) | приймає повідомлення випуску |
| GitHub | System (external) | зберігає код, лог і архів |
| Hugging Face | System (external) | віддає модель ембедингів |

**C4 Context (L1):**

```mermaid
C4Context
    title digest-pipeline — System Context
    Person(reader, "Читач / Оператор", "читає випуски, досліджує лог")
    System(app, "Брехунець", "збирає, відбирає й доставляє новини")
    System_Ext(sched, "Планувальник Claude Code", "стартує сесію двічі на день")
    System_Ext(sources, "Джерела новин", "42 сайти й стрічки")
    System_Ext(tg, "Telegram Bot API", "доставка")
    System_Ext(gh, "GitHub", "код, лог, архів")
    System_Ext(hf, "Hugging Face", "модель ембедингів")
    Rel(sched, app, "запускає випуск", "cron")
    Rel(app, sources, "читає новини", "HTTPS")
    Rel(app, tg, "надсилає випуск", "HTTPS")
    Rel(app, gh, "клонує і пушить", "git")
    Rel(app, hf, "завантажує модель", "HTTPS")
    Rel(tg, reader, "показує випуск", "месенджер")
    Rel(reader, app, "шукає новини", "CLI або сесія Claude")
```

## 4. Solution strategy

**Target surfaces:** `worker` (запуск за розкладом) і `cli` (команди `nd.py`). Власного інтерфейсу немає.

**Top strategic choices (the seeds for ADRs):**

1. **Лог незмінних файлів у репозиторії.** Уся історія лежить поруч із кодом, стан рахують запити. Сервера немає. → [ADR 0001](./adr/0001-store-the-log-as-append-only-parquet-in-git.md), [ADR 0007](./adr/0007-treat-the-git-commit-as-the-run-boundary.md)
2. **Механіку виконує скрипт, судження лишається агенту.** Скрипт збирає, записує й надсилає; агент вирішує, що важливо і чи це повтор. → [ADR 0002](./adr/0002-split-mechanics-to-a-script-and-judgment-to-an-agent.md), [ADR 0006](./adr/0006-read-pages-by-link-pattern-with-agent-fallback.md)
3. **Запуск у запланованій сесії Claude Code.** Не потрібні ні сервер, ні ключ API. → [ADR 0003](./adr/0003-run-as-scheduled-claude-code-sessions.md)
4. **Повтори у два кроки.** Точний збіг адреси відсіює скрипт, схожість за змістом лише підказує Редактору. → [ADR 0004](./adr/0004-deduplicate-by-url-then-by-embedding-hints.md)

## 5. Building block view

Стиль: конвеєр з одного файлу команд. Кожна команда самостійна, стан між ними лежить у файлах. Агент викликає
команди по черзі за інструкцією.

**Internal decomposition:**

```
CLAUDE.md               інструкція запуску для Редактора
config/profile.md       критерії відбору
config/sources.toml     44 джерела
schema/tables.sql       11 таблиць і 2 view
scripts/nd.py           collect · ingest · send · preview · embed · search · sql · export-db · status
data/<table>/date=…/    лог (Parquet)
digests/YYYY/MM/        архів випусків (Markdown)
run/                    файли поточного запуску, не в git
```

**C4 Container (L2):**

```mermaid
C4Container
    title digest-pipeline — Containers
    Person(reader, "Читач / Оператор")
    System_Ext(sched, "Планувальник Claude Code", "розклад")
    Container_Boundary(app, "Брехунець") {
        Container(worker, "Редактор", "сесія Claude Code + CLAUDE.md", "worker: проводить випуск від збору до коміту")
        Container(cli, "nd.py", "Python CLI", "cli: збір, лог, рендер, доставка, пошук")
        ContainerDb(runfiles, "run", "JSON-файли", "кандидати, вибір, повідомлення")
        ContainerDb(log, "Лог", "Parquet у git, DuckDB", "історія й поточний стан")
        ContainerDb(archive, "Архів", "Markdown у git", "тексти випусків")
    }
    System_Ext(sources, "Джерела новин", "RSS і сторінки")
    System_Ext(tg, "Telegram Bot API", "доставка")
    Rel(sched, worker, "стартує", "cron")
    Rel(worker, cli, "викликає команди", "shell")
    Rel(worker, runfiles, "читає кандидатів, пише вибір", "JSON")
    Rel(worker, sources, "дочитує статті", "WebFetch")
    Rel(cli, runfiles, "пише кандидатів і повідомлення", "JSON")
    Rel(cli, log, "дописує і запитує", "DuckDB")
    Rel(cli, archive, "пише випуск", "файл")
    Rel(cli, sources, "збирає", "HTTPS")
    Rel(cli, tg, "надсилає", "HTTPS")
    Rel(reader, cli, "search, sql, status, preview", "shell")
```

## 6. Runtime view

Учасники названі узагальнено, як вимагає SDD: `client` це планувальник, Редактор або Читач, `service` це `nd.py`.

### Збір кандидатів

US-02, US-06.

```mermaid
sequenceDiagram
    autonumber
    participant C as client
    participant S as service
    participant X as external-system
    participant D as data-store
    Note over C,S: Передумова: клон містить лог попереднього запуску
    C->>S: зібрати кандидатів
    S->>D: прочитати відомі адреси й час останнього запуску
    D-->>S: адреси, час
    loop кожне автоматичне джерело
        S->>X: отримати записи
        alt джерело відповіло
            X-->>S: записи
            S->>S: відкинути відомі адреси
        else джерело недоступне
            X-->>S: відмова
            S->>S: запамʼятати причину і продовжити
        end
    end
    alt порівняння за змістом доступне
        S->>D: прочитати вектори новин за 14 днів
        S->>S: додати до 3 схожих новин за змістом, словами й номерами
    else порівняння недоступне
        S->>S: додати схожі за словами й номерами та заголовки за 4 дні
    end
    S->>D: дописати стан джерел, сирі записи, запуск
    Note over S,D: persists source_status, raw_fetches, runs
    S-->>C: кандидати, сторінки для читання вручну, недоступні джерела
    Note over C,S: Стрічка має одну повторну спробу через 3 секунди
```

### Відбір і запис випуску

US-03, US-04.

```mermaid
sequenceDiagram
    autonumber
    participant C as client
    participant X as external-system
    participant S as service
    participant D as data-store
    Note over C: Передумова: кандидати й профіль прочитано
    C->>X: дочитати потрібні сторінки
    X-->>C: зміст
    C->>C: згрупувати події, відібрати, переказати
    C->>S: записати вибір
    S->>D: прочитати поточні версії новин
    loop кожна новина вибору
        alt немає жодного посилання
            S->>S: пропустити і додати попередження
        else невідома рубрика
            S->>S: перенести в технології і додати попередження
        else оновлення наявної новини
            S->>S: створити наступну версію з позначкою
        else нова новина
            S->>S: створити першу версію
        end
    end
    S->>D: дописати новини, посилання, події, випуск
    Note over S,D: persists items, item_urls, item_events, item_links, digests, digest_items
    Note over S,D: відкинуті кандидати теж стають подіями з причиною
    S-->>C: підсумок і попередження
    Note over C,S: Результат: архівний файл і готові повідомлення
```

### Доставка і фіксація

US-01.

```mermaid
sequenceDiagram
    autonumber
    participant C as client
    participant S as service
    participant X as external-system
    participant D as data-store
    Note over C,S: Тригер: випуск записано
    C->>S: доставити випуск
    alt канал не налаштовано
        S->>D: дописати недоставлений випуск
        S-->>C: канал не налаштовано
    else канал налаштовано
        loop кожне повідомлення по черзі
            S->>X: надіслати повідомлення
            X-->>S: підтвердження або відмова
        end
        Note over S,X: до 3 спроб, коли канал просить зачекати. Після іншої помилки зупинка
        alt усі доставлено
            S->>D: дописати успішну доставку
            S-->>C: доставлено все
        else звʼязок обірвався
            S->>D: дописати часткову доставку з причиною
            S-->>C: скільки дійшло і чому зупинилося
        end
    end
    Note over S,D: persists deliveries
    C->>S: порахувати вектори нових новин
    S->>D: дописати вектори
    Note over S,D: persists embeddings
    C->>D: зафіксувати запуск одним комітом
```

З 2026-12-25 спершу йдуть вектори, картинки й коміт випуску, а `send` чекає на сайт, надсилає summary, і доставку фіксує другий коміт
([0008](./adr/0008-send-only-the-summary-to-telegram.md)).

Відомі прогалини цього потоку: перевірки повторного надсилання немає, відновлення з місця обриву немає,
черги недоставленого (dead-letter) немає. Повторна команда надішле випуск спочатку. Див. R-03.

### Дослідження логу

US-05.

```mermaid
sequenceDiagram
    autonumber
    participant C as client
    participant S as service
    participant D as data-store
    C->>S: знайти новини за словами
    S->>D: завантажити лог
    D-->>S: поточні новини й вектори
    S->>S: упорядкувати за словами
    alt вектори й модель доступні
        S->>S: поєднати з близькістю змісту
    else лише слова
        S->>S: лишити порядок за словами
    end
    S-->>C: новини з датою, рубрикою й оцінкою
```

### Перевірка вигляду і стану

US-07.

```mermaid
sequenceDiagram
    autonumber
    participant C as client
    participant S as service
    participant D as data-store
    participant X as external-system
    alt перегляд минулого випуску
        C->>S: показати випуск у поточному вигляді
        S->>D: прочитати випуск і новини
        D-->>S: дані
        opt тестове надсилання
            S->>X: надіслати без запису доставки
        end
        S-->>C: повідомлення випуску
    else перевірка стану
        C->>S: показати стан
        S->>D: прочитати запуски і збої джерел
        S-->>C: останні запуски, проблемні джерела, кількості
    end
```

### Coverage

| Story | Потік | Критерії |
|---|---|---|
| US-01 | Доставка і фіксація | AC-01, AC-02 (гілка обриву), AC-03 (канал не налаштовано) |
| US-02 | Збір кандидатів | AC-04 (відомі адреси), AC-05 (схожі новини) |
| US-03 | Відбір і запис випуску | AC-06 (гілка оновлення) |
| US-04 | Відбір і запис випуску | AC-07, AC-08, AC-09 (події відмови) |
| US-05 | Дослідження логу | AC-10 |
| US-06 | Збір кандидатів | AC-11 (гілка відмови), AC-12 (гілка без порівняння) |
| US-07 | Перевірка вигляду і стану | AC-13, AC-14 |

## 7. Deployment view

Постійного середовища немає. Планувальник двічі на день створює хмарний контейнер Claude Code, той клонує
репозиторій, проводить випуск, пушить коміт і зникає. Одночасно працює один запуск.

| Що | Значення на 2026-12-23 | Де живе |
|---|---|---|
| Розклад | `48 7,18 * * *`, `Europe/Kyiv`; кожен запуск у новому треді | задача «News digest» |
| Середовище | `news-digest`, мережа без обмежень, без setup script | налаштування Claude Code |
| Секрети | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | змінні середовища |
| Модель Редактора | у задачі не вказана, діє типова для акаунта | задача «News digest» |
| Сховище | приватний `peakodev/news-digest` | GitHub |

```mermaid
flowchart LR
    T["Задача News digest"] --> K["Контейнер запуску"]
    K -->|clone| M["main"]
    K -->|merge| P["гілка попереднього запуску"]
    K -->|push| N["нова гілка claude/project-thread-*"]
    K --> TG["Telegram"]
    N -.->|вручну| M
```

**Monitoring:**
- `python scripts/nd.py status` показує останні запуски й джерела зі збоями.
- `deliveries` і `source_status` дають історію доставок і відповідей джерел.
- Автоматичних сповіщень немає. Пропущений слот видно лише з відсутності випуску або з треду запуску.

**Scaling thresholds:**
- Зараз: 5,4 МБ логу за 16 діб, завантаження всього логу близько 0,4 с.
- Лінійна оцінка: близько 120 МБ на рік. Кожна команда читає лог цілком, тому час ростиме разом із ним. Межі для переходу на інше сховище не встановлено.

## 8. Crosscutting concepts

| Concept | Convention | Where defined |
|---|---|---|
| Logging | підсумок команди в stdout, попередження `WARN` | `scripts/nd.py:535-539` |
| Authentication | токен бота зі змінних середовища; репозиторій через доступ сесії | `scripts/nd.py:757`, [`CLAUDE.md`](../../../CLAUDE.md) |
| Error handling | збій джерела не зупиняє запуск; код 3 означає «не налаштовано», 1 помилку доставки | [`contracts/cli.md`](./contracts/cli.md) |
| ID strategy | час для запусків, дата й хеш першої адреси для новин | `scripts/nd.py:442` |
| Versioning | зміна новини додає рядок із `version + 1`; поточний стан рахує view | `schema/tables.sql:113` |
| URL normalisation | https, без `www.`, фрагмента, хвостового `/` і трекінгових параметрів | `scripts/nd.py:79` |
| Transactions | межею є git-коміт | [ADR 0007](./adr/0007-treat-the-git-commit-as-the-run-boundary.md) |
| Time | UTC у даних, `Europe/Kyiv` для Читача | `scripts/nd.py:45` |
| Escaping | текст новини екранується перед розміткою Telegram | `scripts/nd.py:571` |
| Internationalisation | українська для Читача, оригінальний заголовок зберігається | `config/profile.md`, `CLAUDE.md:4` |
| Events | журнал `item_events`, без брокера | [`contracts/events.md`](./contracts/events.md) |

## 9. Architecture decisions

| # | Title | Status | Section |
|---|---|---|---|
| [0001](./adr/0001-store-the-log-as-append-only-parquet-in-git.md) | Store the log as append-only Parquet in git | Accepted | §4, §8 |
| [0002](./adr/0002-split-mechanics-to-a-script-and-judgment-to-an-agent.md) | Split mechanics to a script and judgment to an agent | Accepted | §4, §5 |
| [0003](./adr/0003-run-as-scheduled-claude-code-sessions.md) | Run as scheduled Claude Code sessions | Accepted | §4, §7 |
| [0004](./adr/0004-deduplicate-by-url-then-by-embedding-hints.md) | Deduplicate by URL, then by embedding hints | Accepted | §4, §6 |
| [0005](./adr/0005-send-one-telegram-message-per-item.md) | Send one Telegram message per item | Superseded by 0008 | §4, §6 |
| [0006](./adr/0006-read-pages-by-link-pattern-with-agent-fallback.md) | Read pages by link pattern with agent fallback | Accepted | §4, §5 |
| [0007](./adr/0007-treat-the-git-commit-as-the-run-boundary.md) | Treat the git commit as the run boundary | Accepted | §4, §8 |
| [0008](./adr/0008-send-only-the-summary-to-telegram.md) | Send only the summary to Telegram | Accepted | §4, §6 |

## 10. Quality requirements

**QG-1. Регулярність**
- **When:** настає слот, а частина джерел недоступна.
- **Then:** 2 випуски на день, до 08:00 і 19:00 за Києвом, по 15–20 новин.
- **How verify:** порівняти успішні записи `deliveries` зі слотами. Факт за 9–23 грудня: 44 з 45.

**QG-2. Без повторів**
- **When:** про відому подію пише ще одне джерело.
- **Then:** Редактор бачить схожу новину й позначає дубль або оновлення. Числова ціль: TBD (spec Q-02).
- **How verify:** вибірково переглянути новини з однаковими адресами або високою схожістю. Регулярного заміру немає.

**QG-3. Незмінна історія**
- **When:** завершується будь-який запуск.
- **Then:** 0 змінених або видалених файлів у `data/`.
- **How verify:** `git log --diff-filter=MDR --name-status -- data`. Факт на `2425a10`: порожній результат.

## 11. Risks and technical debt

| # | Risk / debt | Severity | Mitigation | Owner |
|---|---|---|---|---|
| R-01 | `main` відстає від логу: сесії пушать у власні гілки, і на 2026-12-23 `main` позаду на 9 комітів. `collect` у свіжому клоні бачить старий стан і пропонує вже оброблене | High | зараз сесія сама знаходить і мерджить останню гілку, але кроку немає в `CLAUDE.md`; потрібне стале місце для стану | Nazar |
| R-02 | Збій сесії між записом і комітом втрачає запуск. Так пропущено слот 13:00 2026-12-23: вибір було записано, а сесія зупинилася на доставці через помилку доступу до акаунта | High | сповіщення про пропущений слот і повторний запуск; зараз немає ні того, ні того | Nazar |
| R-03 | Обрив доставки не відновлюється, а повторна команда дублює вже надіслане. Траплялося 17 і 21 грудня; сесія досилала решту вручну | High | надсилання з місця обриву й перевірка попередніх доставок | Nazar |
| R-04 | `collect` до оновлення гілки лишає в лозі зайві запуски: 11 запусків без випуску дали 4250 із 7468 рядків `raw_fetches` (57%) | Medium | правильний порядок кроків; для аналізу відкидати запуски без випуску | Nazar |
| R-05 | `item_id` залежить від дати й першої адреси. Дві новини за день зі спільною адресою, як-от сторінка релізів, отримують той самий id, і одна зникає з `current_items`. Сталося 2026-12-16 з `n20261216-58dfbe` | Medium | унікальніша адреса першою або перевірка збігу під час запису | Nazar |
| R-06 | Вектор не оновлюється з новою версією новини: 53 оновлення 39 новин мають вектор першої версії | Low | рахувати вектор на версію | Nazar |
| R-07 | Недовірені статті потрапляють до агента, який має токен бота, вільну мережу й право запису | Medium | відокремити секрет доставки від читання; зараз діють лише правила в `CLAUDE.md` | Nazar |
| R-08 | Немає тестів, лінтера й CI, версії бібліотек не закріплені | Medium | [план тестів](./test-plan.md), закріплення версій | Nazar |
| R-09 | `robot-report` і mezha.ua закривають сайт від скриптів перевіркою Cloudflare: перший днями, другий постійно | Low | перевірку не обходимо: Межа читається з Telegram-каналу редакції, робототехніку доповнюють `techcrunch-robotics` і `robotics-automation-news`; після збою джерела `collect` бере його новини від останньої вдалої відповіді, але не старші за 72 години | Nazar |
| OQ-1 | Open architectural decision: де жити актуальному стану логу (`main`, окрема гілка даних чи зовнішнє сховище) | Open question | вирішити перед `specify` кроку «Єдине місце для стану» | Nazar |

**Accepted debt (acceptable in v1, plan to fix later):**
- Весь код в одному файлі: для 950 рядків це зручно, поділ знадобиться разом із тестами.
- Розклад і промпт задачі не версіонуються; їхній стан записано в §7.

## 12. Glossary

Повний глосарій: [`CONTEXT.md`](../../../CONTEXT.md). Технічні терміни:

| Term | Meaning |
|---|---|
| `run_id` | час старту `collect` в UTC, наприклад `20261223T1648Z` |
| Канонічний URL | нормалізована адреса, за якою порівнюються статті |
| `link_pattern` | регулярний вираз, що виділяє статті серед посилань сторінки або дописів Telegram-каналу |
| RRF | злиття двох рейтингів пошуку за місцями, а не за оцінками |
| Гілка запуску | `claude/project-thread-*`, куди сесія пушить коміт випуску |
