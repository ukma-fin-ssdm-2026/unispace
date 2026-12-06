# UniSpace 

---

[![CI Pipeline](https://github.com/ukma-fin-ssdm-2026/unispace/actions/workflows/ci.yml/badge.svg)](https://github.com/ukma-fin-ssdm-2026/unispace/actions/workflows/ci.yml) [![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/ukma-fin-ssdm-2026/unispace/badges/coverage.json)](https://github.com/ukma-fin-ssdm-2026/unispace/actions) [![Release](https://img.shields.io/github/v/release/ukma-fin-ssdm-2026/unispace?label=release)](https://github.com/ukma-fin-ssdm-2026/unispace/releases)

**Жива система:**
* Web UI (Фронтенд на Render) [(Відкрити застосунок)](https://unispace-front.onrender.com/login/)

**Інтерактивна API Документація:**
* Swagger UI [(Статична версія на GitHub Pages)](https://ukma-fin-ssdm-2026.github.io/unispace/)
* Swagger UI [(Живий бекенд на Render)](https://unispace-wtf6.onrender.com/api/docs/)

---

## Опис проєкту
Розклад університету публікується в САЗ, але САЗ фіксує лише початковий стан: яка пара, у якої групи, в якій аудиторії. Реальні зміни — перенесення пари в інший кабінет, тимчасова зайнятість приміщення, накладки двох занять в одній аудиторії — відбуваються поза системою, узгоджуються в месенджерах і часто доходять до студентів із запізненням або не доходять узагалі.

UniSpace — вебзастосунок, який працює як шар керування аудиторним фондом поверх САЗу. Диспетчер імпортує розклад із САЗу (завантажує збережену сторінку розкладу), і система створює на його основі бронювання аудиторій за замовчуванням. Викладач може змінити аудиторію свого заняття; система при цьому гарантує, що дві пари не опиняться в одному приміщенні одночасно, підбирає вільні альтернативи за місткістю та корпусом і повідомляє всіх, кого зміна стосується. Джерелом істини щодо самого розкладу — предметів, груп, часу занять — лишається САЗ; UniSpace керує виключно розподілом приміщень.

## Основні функції проєкту
* **Імпорт розкладу:** диспетчер завантажує збережену сторінку розкладу із САЗ або файл розкладу факультету у форматі Word (`.docx`), система розбирає його та створює заняття й бронювання (автоматичного імпорту немає: САЗ не має API і показує розклад лише після входу).
* **Конфлікти імпорту:** якщо в розкладі два заняття припадають на одну аудиторію, система фіксує конфлікт, сповіщає викладачів, а диспетчер на сторінці «Конфлікти» призначає одному із занять іншу вільну аудиторію.
* **Створення бронювань:** гнучке бронювання аудиторій для занять або заходів.
* **Управління аудиторним фондом:** контроль статусу та доступності приміщень.
* **Попередження конфліктів:** алгоритми недопущення накладок (Race Condition) та подвійного бронювання однієї аудиторії.
* **Сповіщення:** студенти отримують лист (із проєктної скриньки `unispace.notifications@gmail.com`) і сповіщення в застосунку про зміну аудиторії, викладачі — про конфлікти розкладу; непрочитані видно на дзвіночку у верхній панелі.
* **Журнал аудиту:** кожне перенесення і скасування записується з автором, часом і причиною; записи не можна змінити чи видалити навіть в обхід застосунку (тригер PostgreSQL).
* **Інтелектуальний пошук:** підбір вільних приміщень на основі заданої місткості, часу та необхідного обладнання.
* **Безпечна авторизація:** єдиний вхід до системи (SSO) через університетський акаунт Microsoft (Entra ID) з підтримкою ролей користувачів.

## Стек технологій
* **Backend:** Python (Django, Django REST Framework)
* **Frontend:** HTML5, CSS, JS, Django Templates, WhiteNoise
* **База даних:** PostgreSQL (локальна розробка через Docker Compose (`Backend/docker-compose.yml`) та продакшн на Render; міграції вимагають обов'язкової підтримки PostgreSQL та розширення GiST) 
* **CI/CD, Тестування & Інструменти якості:** GitHub Actions, GitHub Flow, pytest, coverage, Flake8, Black, Bandit, pip-audit, Pre-commit, mutmut, hypothesis

## Інструкція із запуску (Локально)
Оскільки архітектура передбачає фізичне розділення на два незалежні Django-проєкти, для повноцінної роботи системи необхідно запустити обидва сервери:

**1. Запуск Backend (REST API та Документація)**
- Клонуйте репозиторій та перейдіть у папку бекенду: `cd Backend`
- Створіть віртуальне середовище: `python -m venv .venv`
- Активуйте віртуальне середовище:
  - **Windows:** `.\.venv\Scripts\activate`
  - **macOS / Linux:** `source .venv/bin/activate`
- Налаштуйте змінні середовища:
  - Створіть копію файлу `.env.example` і назвіть її `.env`
  - Відкрийте `.env` і впишіть свої локальні налаштування для доступу до бази даних (логін, пароль) та `SECRET_KEY`, а також дані для інтеграції з Microsoft (за потреби `MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`).
- Для локального входу через Microsoft у `Backend/.env` мають бути `DEBUG=True`, `MS_REDIRECT_URI=http://localhost:8000/auth/microsoft/callback/` та `LOGIN_REDIRECT_URL=http://localhost:8001/` (саме `localhost`: Microsoft Entra не приймає `http://127.0.0.1` як Redirect URI). Без `DEBUG=True` cookie стають `Secure` і браузер не зберігає їх по `http`.
- **Важливо (Ізоляція кук сесій):** У режимі локальної розробки бекенд і фронтенд працюють на різних портах. Щоб уникнути перезапису сесійних кук між ними, переконайтеся, що у `settings.py` бекенду встановлено унікальне ім'я куки:
```python
SESSION_COOKIE_NAME = "api_sessionid"
CSRF_COOKIE_NAME = "api_csrftoken"
```
- Підготуйте базу даних:
  - Запустіть PostgreSQL локально або скористайтеся конфігурацією з `Backend/docker-compose.yml`.
  - Створіть порожню базу даних (наприклад, `CREATE DATABASE unispace;`).
  - Увійдіть у створену базу даних та активуйте обов'язкове розширення для перевірки часових перетинів і унікальності бронювань (GiST-індекси):
```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;
```
- Встановіть залежності: `pip install -r requirements.txt`
- Встановіть інструменти перевірки якості (виконайте ці дві команди **у корені проєкту**):
  - `pip install -r Backend/requirements-dev.txt`
  - `pre-commit install`
- Застосуйте міграції бази даних: `python manage.py migrate`
- Заповніть базу початковими даними (деталі про тестових користувачів див. у розділі нижче): `python manage.py seed_demo`
- Запустіть сервер розробки: `python manage.py runserver 8000`
- *Специфікація OpenAPI генерується автоматично. Swagger UI доступний за адресою: `http://localhost:8000/api/docs/`*

**2. Запуск Frontend (Web UI)**
- Відкрийте нову вкладку терміналу та перейдіть у папку фронтенду: `cd Frontend`
- Створіть віртуальне середовище: `python -m venv .venv`
- Активуйте віртуальне середовище:
  - **Windows:** `.\.venv\Scripts\activate`
  - **macOS / Linux:** `source .venv/bin/activate`
- Налаштуйте змінні середовища:
  - Створіть копію файлу `.env.example` і назвіть її `.env`
  - Відкрийте `.env` і впишіть туди свій `SECRET_KEY` та переконайтеся, що `BACKEND_API_URL` вказує на ваш локальний бекенд: `BACKEND_API_URL=http://localhost:8000/api/v1/` (без цієї змінної кнопка входу веде на бекенд на Render).
- Встановіть залежності:
  - `pip install -r requirements.txt`
  - `pip install -r requirements-dev.txt`
- *Примітка щодо якості коду:* Переконайтеся, що ви виконали команду `pre-commit install` у **корені всього репозиторію**, щоб активувати автоматичні перевірки для фронтенду.
- Застосуйте міграції (для внутрішніх таблиць сесій Django): `python manage.py migrate`
- Запустіть сервер розробки на іншому порту: `python manage.py runserver 8001`
- *Клієнтський вебзастосунок доступний за адресою: `http://localhost:8001/`. Використовуйте `localhost`, а не `127.0.0.1`: сесійні cookie прив'язані до хоста, а Microsoft повертає браузер на `localhost` (Redirect URI). Якщо вхід через Microsoft почати на `127.0.0.1`, бекенд спершу перенаправить на `localhost`, і після входу ви опинитеся на `http://localhost:8001/`.*

### Локальна авторизація та тестові дані

* **Локальний вхід у систему (без Microsoft):**
  Для зручної розробки ви можете авторизуватися без корпоративного акаунта. На сторінці логіну фронтенду натисніть потрібну роль у блоці "Локальне тестування (Dev Login)". Система автоматично створить тестову сесію та пустить вас у застосунок.
  
 > **Примітка щодо безпеки:** Блок Dev Login призначений для локальної розробки та демонстрації. На продакшені (`DEBUG=False`) бекенд блокує ендпоінт `/auth/dev-login/` (`403 Forbidden`), якщо явно не ввімкнено змінну середовища `ALLOW_DEV_LOGIN=True`. Основний вхід на живому сайті здійснюється через Microsoft Entra ID.

* **Наповнення бази демонстраційними даними:**
  Щоб після входу система не була порожньою, ви можете згенерувати розклад, приміщення та тестові бронювання. **Увага:** Ця команда працює лише в режимі локальної розробки, коли встановлено `DEBUG=True`.
  
  Виконайте команду:
  `python manage.py seed_demo`
  
  Команда (знаходиться у [`Backend/api/management/commands/seed_demo.py`](Backend/api/management/commands/seed_demo.py)) створить необхідну структуру (аудиторії, заняття, групи) та синхронізує її з тестовими користувачами локального входу:
  - **Студент:** `demo.student@example.com` (Андрій Петренко, група ІПЗ-31)
  - **Викладач:** `demo.teacher@example.com` (Олена Коваль)
  - **Диспетчер:** `demo.dispatcher@example.com` (Марія Шевченко)

## Розгортання на Render (Deployment)
Проєкт розгортається на хмарній платформі Render і складається з трьох пов'язаних компонентів: бази даних PostgreSQL (`unispace-db`), бекенду (`unispace`) та фронтенду (`unispace-front`).

### 1. База даних (PostgreSQL)
* Створіть новий PostgreSQL інстанс на Render (наприклад, `unispace-db`).
* Скопіюйте **Internal Database URL** для підключення з бекенду.

### 2. Backend (REST API)
* **Root Directory:** `Backend`
* **Build Command:** `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput`
* **Start Command:** `gunicorn Backend.wsgi:application --timeout 45`

**Необхідні змінні середовища (Environment Variables):**
* `PYTHON_VERSION` = `3.12.0`
* `SECRET_KEY` = `<ваш-унікальний-секретний-ключ>`
* `DEBUG` = `False`
* `ALLOW_DEV_LOGIN` = `True` *(дозволяє використання Dev Login на Render для демонстрації та тестування)*
* `ALLOWED_HOSTS` = `unispace-wtf6.onrender.com`
* `DATABASE_URL` = `<url-бази>` *(Internal Database URL від `unispace-db`)*
* **Дані для інтеграції з Microsoft (SSO).** Отримайте ці ключі, зареєструвавши застосунок у порталі Microsoft Entra ID (Azure AD):
  * `MS_TENANT_ID` = `<ідентифікатор-організації>` *(Directory/Tenant ID)*
  * `MS_CLIENT_ID` = `<ідентифікатор-застосунку>` *(Application/Client ID)*
  * `MS_CLIENT_SECRET` = `<секретний-ключ>` *(Client Secret/Value)*
* `MS_REDIRECT_URI` = `https://unispace-wtf6.onrender.com/auth/microsoft/callback/`
* `LOGIN_REDIRECT_URL` = `https://unispace-front.onrender.com/`
* **Email-сповіщення (Brevo SMTP):** Для надсилання листів про зміну аудиторії налаштовано проєктну скриньку `unispace.notifications@gmail.com` (підтверджену як відправника в Brevo) та SMTP-сервіс Brevo:
  * `EMAIL_HOST` = `smtp-relay.brevo.com`
  * `EMAIL_PORT` = `587`
  * `EMAIL_HOST_USER` = `c7066b001@smtp-brevo.com`
  * `EMAIL_HOST_PASSWORD` = `<smtp-ключ-brevo>`
  * `DEFAULT_FROM_EMAIL` = `UniSpace <unispace.notifications@gmail.com>`
  * `FRONTEND_BASE_URL` = `https://unispace-front.onrender.com`

### 3. Frontend (Web UI)
Оскільки фронтенд також працює на базі Django, він розгортається аналогічно, використовуючи WhiteNoise для роздачі статичних файлів (CSS, JS).
* **Root Directory:** `Frontend`
* **Build Command:** `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput`
* **Start Command:** `gunicorn Frontend.wsgi:application`

**Необхідні змінні середовища (Environment Variables):**
* `PYTHON_VERSION` = `3.12.0`
* `SECRET_KEY` = `<ваш-унікальний-секретний-ключ>`
* `DEBUG` = `False`
* `ALLOWED_HOSTS` = `unispace-front.onrender.com`
* `BACKEND_API_URL` = `https://unispace-wtf6.onrender.com/api/v1/`

> **Важлива примітка щодо безпеки:** Щоб авторизація запрацювала, адресу, вказану в `MS_REDIRECT_URI` вашого бекенду, необхідно обов'язково додати до списку дозволених "Redirect URIs" у налаштуваннях застосунку на порталі Microsoft Entra ID.

## Проєктування та реалізація API
Усі артефакти, що стосуються RESTful API та Code-First підходу, зберігаються у відповідних директоріях (зверніть увагу: вихідний код розміщено в ізольованому Django-додатку):
* Вихідний код API з анотаціями [(API Source Code)](Backend/api/)
* Специфікація OpenAPI [(OpenAPI YAML)](docs/api/openapi-generated.yaml)
* Дизайн API [(API Design)](docs/api/api-design.md)
* Атрибути якості API [(Quality Attributes)](docs/api/quality-attributes.md)
* Файл Swagger UI [(Swagger UI Index)](docs/api/index.html)

**Генерація OpenAPI:**
Контракт API (OpenAPI) створюється автоматично на основі нашого коду завдяки бібліотеці `drf-spectacular`. Щоб вручну оновити файл специфікації після внесення змін до серіалізаторів чи контролерів, виконайте команду:
`python manage.py spectacular --file docs/api/openapi-generated.yaml`

## Архітектура системи
Архітектурна документація, моделі даних та діаграми зберігаються в директорії `docs/architecture/`:
- Архітектурний огляд [(High-Level Design)](docs/architecture/high-level-design.md)
- Матриця простежуваності архітектури [(Traceability Matrix)](docs/architecture/traceability-matrix.md)
- Модель даних [(Data Model)](docs/architecture/data-model.md)
- Модель загроз STRIDE [(Threat Model)](docs/architecture/threat-model.md)
- Архітектурні рішення [(ADR)](docs/architecture/decisions/)
- UML Діаграми [(UML)](docs/architecture/uml/)

## Артефакти вимог
Усі вимоги, користувацькі історії та матриця простежуваності зберігаються в директорії `docs/requirements/`:
* Вимоги до системи [(FR та NFR)](docs/requirements/requirements.md)
* Користувацькі історії [(User Stories)](docs/requirements/user-stories.md)
* Матриця простежуваності [(RTM)](docs/requirements/rtm.md)

## Проєктна документація
Загальна інформація про організацію роботи, цілі та поточний стан проєкту:
* Опис проєкту [(Project Description)](Project-Description.md)
* Статут команди [(Team Charter)](TeamCharter.md)
* Прогрес реалізації проєкту [(Progress)](docs/code-quality/progress.md)
* Журнал змін і релізи [(Changelog)](CHANGELOG.md) *(Генерується автоматично через Release Please на основі Conventional Commits)*
* Конфігурація проєкту та версія [(Frontend pyproject.toml)](Frontend/pyproject.toml)

## Якість коду та Надійність
Звіти про інспекцію коду, аналіз безпеки, метрики доставки, рефакторинг та стійкість системи до збоїв:
* Звіт з DORA-метрик та план покращень CI/CD [(DORA Summary)](docs/ci-cd/dora-summary.md)
* Сирі дані телеметрії CI/CD [(Metrics Raw)](docs/ci-cd/metrics-raw.md)
* Звіт про командний огляд коду [(Code Review Report)](docs/code-quality/review-report.md)
* Звіт зі статичного аналізу та безпеки [(Static Analysis)](docs/code-quality/static-analysis.md)
* Звіт рефакторингу SonarQube Cloud [(SonarQube Report)](docs/refactoring/sonarcloud-report.md)
* Аналіз ризиків надійності [(Scavenger Hunt)](docs/reliability/scavenger-hunt.md)
* Звіт про надійність та відмовостійкість [(Reliability Report)](docs/reliability/reliability-report.md)

**Локальні перевірки (Pre-commit hooks):**
Для підтримання стандартів коду в проєкті налаштовано автоматичні перевірки безпосередньо перед комітом 
(через [`.pre-commit-config.yaml`](.pre-commit-config.yaml)). Окрім форматування (`black`) та лінтингу (`flake8`), 
вони включають сканер секретів (`gitleaks`), який запобігає випадковому публікуванню паролів, токенів та приватних ключів на GitHub. 
Детальний опис та результати роботи хуків наведено у [звіті зі статичного аналізу](docs/code-quality/static-analysis.md).

## Тестування
Процес розробки побудований на принципах Test-Driven Development (TDD). Наразі бекенд покрито **33 тестовими модулями (435 тестів)** у `Backend/api/tests/` із загальним покриттям **97%**. Усі артефакти, пов'язані з тестуванням та налагодженням, зберігаються у директорії `docs/testing/` та у відповідних модулях коду:

* Стратегія тестування [(Testing Strategy)](docs/testing/testing-strategy.md)
* Журнал налагодження [(Debugging Log)](docs/testing/debugging-log.md)
* План тестування [(Test Plan)](docs/validation/test-plan.md)
* Журнал оглядів [(Review Log)](docs/validation/review-log.md)
* Модульні тести [(Unit Tests)](Backend/api/tests/unit/)
* Інтеграційні тести [(Integration Tests)](Backend/api/tests/integration/)
* Тести надійності та ін'єкції збоїв [(Reliability Tests)](Backend/api/tests/reliability/)
* Розширене тестування: мутаційне (Mutmut) та на основі властивостей (Hypothesis) для перевірки бізнес-правил.

**Запуск тестів та перевірка покриття:**

Оскільки проєкт використовує фікстури та плагіни `pytest`, усі тести запускаються виключно через цей фреймворк. Щоб запустити тести локально та згенерувати звіт про покриття коду, виконайте наступні команди з папки бекенду:
```bash
cd Backend

# Запуск усіх тестів
python -m pytest

# Запуск із перевіркою покриття та генерацією HTML-звіту (htmlcov/)
python -m pytest --cov=api --cov-branch --cov-report=html
```

## Відеоматеріали та демонстрації
* **Демонстраційне відео системи (Проміжний захист):** демонстрація роботи системи наживо для студента, викладача і диспетчера (тривалість 4–5 хвилин) доступна за посиланням у файлі [`Labs/midterm-presentation.txt`](Labs/midterm-presentation.txt).
* **Відео процесу TDD:** практичну реалізацію підходу Test-Driven Development (TDD) було продемонстровано в межах Лабораторної роботи №6 (`Labs/Lab06/`). Посилання на індивідуальні відео від кожної учасниці містяться у текстових файлах `video_[ім'я].txt` у відповідній папці.
* **Звіти та демонстрації виконання лаб:** відеозвіти про хід роботи та результати для інших лабораторних робіт (від `Labs/Lab01/` до `Labs/Lab10/`) розташовані у відповідних директоріях у файлах `video_[ім'я].txt`.

## Фінальний захист та рефлексія
Підсумкові артефакти проєкту та індивідуальні есе-рефлексії учасниць команди:
* Фінальний звіт проєкту [(Final Report)](Labs/final-report.md)
* Індивідуальні рефлексії:
  * Дар'я Мельник — [`Labs/reflection_daria_melnyk.md`](Labs/reflection_daria_melnyk.md)
  * Ольга Михайлик — [`Labs/reflection_olha_mykhailyk.md`](Labs/reflection_olha_mykhailyk.md)
  * Анастасія Трекурова — [`Labs/reflection_anastasiia_trekurova.md`](Labs/reflection_anastasiia_trekurova.md)
  * Ксенія Тимохина — [`Labs/reflection_kseniia_tymokhyna.md`](Labs/reflection_kseniia_tymokhyna.md)
  * Дар'я Спіріна — [`Labs/reflection_daria_spirina.md`](Labs/reflection_daria_spirina.md)

## Робочий процес
Ми дотримуємося стратегії гілкування **GitHub Flow**. Процес розробки складається з наступних кроків:
1. **Створення гілки:** відгалуження від актуальної `main` (наприклад, `feat/room-search` або `fix/conflict-detection`).
2. **Коміти:** збереження змін невеликими логічними частинами. Повідомлення оформлюються за стандартом Conventional Commits (наприклад, `feat: add room availability check`).
3. **Pull Request:** відкриття PR у гілку `main`.
4. **Автоматичні перевірки (CI):** кожен PR зобов'язаний успішно пройти всі перевірки GitHub Actions (форматування `black`, лінтер `flake8`, аналізатор безпеки `bandit`). Для PR зі змінами лише в документації важкі перевірки умовно пропускаються; перевірка простежуваності зберігається. На кожен push у main запускається повний набір перевірок. Завдяки оптимізації пайплайну в межах аналітики DORA (Лабораторна 10), процес перевірок підтримує паралелізм `concurrency` для уникнення черг, збалансовані тайм-аути та стійкість до мережевих збоїв під час завантаження артефактів. Усі тести також мають успішно завершитися з підтвердженим порогом покриття коду не нижче 75%.
5. **Огляд коду (Code Review):** схвалення (Approve) мінімум від 1 учасника команди (для важливих документів — перегляд усією командою).
6. **Злиття (Squash and Merge):** після схвалення та успішного проходження CI код додається до `main`. **Важливо:** злиття Pull Request'ів відбувається **виключно** методом "Squash and merge". Усі проміжні коміти з робочої гілки об'єднуються в один фінальний, назва якого автоматично береться із заголовка PR (Pull request title). Це гарантує ідеальну чистоту історії `main` та коректну роботу автоматичних релізів.
7. **Автоматизація релізів (Release Please):** злиття PR з гілкою `main` автоматично тригерить екшн `release-please`. Він аналізує історію комітів за стандартом Conventional Commits, оновлює версії, генерує `CHANGELOG.md` та створює новий Release PR. Після його затвердження створюється відповідний тег і реліз на GitHub.

## Інформація про команду
| Учасниця                | GitHub                                                 | Постійні ролі                                                                                                                                                                                                               |
|:------------------------|:-------------------------------------------------------|:----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Дар'я Мельник**       | [@DarkHeavenAngel](https://github.com/DarkHeavenAngel) | Супроводжувач репо, Керівник якості, Керівник архітектури, Backend Lead, Керівник прототипу, Керівник тестування, Менеджер оглядів, Менеджер релізу, Інженер надійності, Проєктувальник покращень                           |
| **Ольга Михайлик**      | [@plusikkk](https://github.com/plusikkk)               | Супроводжувач СІ, Керівник простежуваності, Integration Lead, Керівник якості, Керівник інтеграції, Аналітик якості, Інженер з тестування, Тестувальник надійності, Аналітик даних CI/CD                                    |
| **Анастасія Трекурова** | [@stacytrek](https://github.com/stacytrek)             | Керівник документації, Стратег тестування, Відповідальний за документацію, Керівник рефакторингу                                                                                                                            |
| **Ксенія Тимохина**     | [@XenonTim](https://github.com/XenonTim)               | Керівник трекера завдань, Керівник вимог, Керівник UML, API Design Lead, Рецензент коду, Керівник налагодження, Планувальник тестів, Аналітик коду, Аналітик DORA                                                           |
| **Дар'я Спіріна**       | [@Hedgehog-blue](https://github.com/Hedgehog-blue)     | Керівник опису проєкту, Керівник функціональних вимог, Керівник моделі даних і загроз, Quality Lead, Аналітик безпеки, Керівник тестових дублерів, Рецензент ШІ-коду, Дослідник ризиків, Аналітик відмов, Інженер конвеєра  |

> **Примітка щодо використання ШІ:** Детальні інструкції з локального запуску, конфігурації змінних середовища та розгортання проєкту на Render були структуровані та написані за допомогою штучного інтелекту. Крім того, ШІ використовувався для формулювання та стилізації тексту нових розділів, щоб він органічно відповідав загальному стилю та формату вже написаного `README.md`. Усі наведені тексти, команди, параметри та конфігурації ретельно перевірені та верифіковані командою розробників.
