# UniSpace

[![CI Pipeline](https://github.com/ukma-fin-ssdm-2026/unispace/actions/workflows/ci.yml/badge.svg)](https://github.com/ukma-fin-ssdm-2026/unispace/actions/workflows/ci.yml) [![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/ukma-fin-ssdm-2026/unispace/badges/coverage.json)](https://github.com/ukma-fin-ssdm-2026/unispace/actions) [![Release](https://img.shields.io/github/v/release/ukma-fin-ssdm-2026/unispace?label=release)](https://github.com/ukma-fin-ssdm-2026/unispace/releases)

**Застосунок:** [Web UI на Render](https://unispace-front.onrender.com/login/)  
**Swagger UI:** [Статична специфікація (GitHub Pages)](https://ukma-fin-ssdm-2026.github.io/unispace/) · [Живий бекенд (Render)](https://unispace-wtf6.onrender.com/api/docs/)

## Опис проєкту
Розклад університету публікується в САЗ, але САЗ фіксує лише початковий стан: яка пара, у якої групи, в якій аудиторії. Реальні зміни — перенесення пари в інший кабінет, тимчасова зайнятість приміщення, накладки двох занять в одній аудиторії — відбуваються поза системою, узгоджуються в месенджерах і часто доходять до студентів із запізненням або не доходять узагалі.

UniSpace — вебзастосунок, який працює як шар керування аудиторним фондом поверх САЗу. Диспетчер імпортує розклад із САЗу (завантажує збережену сторінку розкладу), і система створює на його основі бронювання аудиторій за замовчуванням. Викладач може змінити аудиторію свого заняття; система при цьому гарантує, що дві пари не опиняться в одному приміщенні одночасно, підбирає вільні альтернативи за місткістю та корпусом і повідомляє всіх, кого зміна стосується. Джерелом істини щодо самого розкладу — предметів, груп, часу занять — лишається САЗ; UniSpace керує виключно розподілом приміщень.

## Основні функції проєкту

| Функція                 | Що робить                                                                                                                                    |
|:------------------------|:---------------------------------------------------------------------------------------------------------------------------------------------|
| **Імпорт розкладу**     | Завантаження збереженої сторінки САЗ або `.docx` (автоімпорту немає через відсутність API в САЗ) та автоматичне створення занять і бронювань |
| **Конфлікти та захист** | Виявлення накладок при імпорті (сторінка «Конфлікти» для диспетчера) і захист від Race Condition та подвійного бронювання                    |
| **Аудиторії та пошук**  | Бронювання для занять/заходів, контроль доступності приміщень і підбір вільних аудиторій за місткістю, часом та обладнанням                  |
| **Сповіщення**          | Email (`unispace.notifications@gmail.com`) та in-app сповіщення (дзвіночок) для студентів про зміни й викладачів про конфлікти               |
| **Журнал аудиту**       | Незмінний лог перенесень і скасувань (автор, час, причина), захищений тригером PostgreSQL навіть в обхід застосунку                          |
| **Авторизація**         | Єдиний вхід (SSO) через Microsoft Entra ID із підтримкою ролей користувачів                                                                  |

## Стек технологій
* **Backend:** Python (Django, Django REST Framework)
* **Frontend:** HTML5, CSS, JS, Django Templates, WhiteNoise
* **База даних:** PostgreSQL (локальна розробка через Docker Compose (`Backend/docker-compose.yml`) та продакшн на Render; міграції вимагають обов'язкової підтримки PostgreSQL та розширення GiST) 
* **CI/CD, Тестування & Інструменти якості:** GitHub Actions, GitHub Flow, pytest, coverage, Flake8, Black, Bandit, pip-audit, Pre-commit, mutmut, hypothesis

## Інструкція із запуску (Локально)
Оскільки архітектура передбачає фізичне розділення на два незалежні Django-проєкти, для повноцінної роботи системи необхідно запустити обидва сервери:

### 1. Запуск Backend (REST API та Документація)
* Клонуйте репозиторій та перейдіть у папку бекенду: `cd Backend`
* Створіть віртуальне середовище: `python -m venv .venv`
* Активуйте віртуальне середовище:
  * **Windows:** `.\.venv\Scripts\activate`
  * **macOS / Linux:** `source .venv/bin/activate`
* Налаштуйте змінні середовища: створіть `.env` із `.env.example` та заповніть `SECRET_KEY` і параметри доступу до бази даних (для локального входу через Microsoft див. примітку нижче).
* Підготуйте базу даних: запустіть PostgreSQL локально або через `Backend/docker-compose.yml`, створіть порожню базу (наприклад, `CREATE DATABASE unispace;`) та активуйте в ній обов'язкове розширення для GiST-індексів: `CREATE EXTENSION IF NOT EXISTS btree_gist;`
* Встановіть залежності: `pip install -r requirements.txt`
* Встановіть інструменти перевірки якості (**у корені проєкту**): `pip install -r Backend/requirements-dev.txt` та `pre-commit install`
* Застосуйте міграції бази даних: `python manage.py migrate`
* Заповніть базу початковими даними (деталі у розділі нижче): `python manage.py seed_demo`
* Запустіть сервер розробки: `python manage.py runserver 8000`
* *Специфікація OpenAPI генерується автоматично. Swagger UI доступний за адресою: `http://localhost:8000/api/docs/`*

<details>
<summary><strong>Додатково: локальний вхід через Microsoft (SSO) та ізоляція cookie</strong></summary>

* Для локального входу через Microsoft додайте у `Backend/.env` параметри інтеграції (`MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`), а також:
  * `DEBUG=True` *(без цього cookie стають `Secure` і браузер не зберігає їх по `http`)*
  * `MS_REDIRECT_URI=http://localhost:8000/auth/microsoft/callback/` *(саме `localhost`: Microsoft Entra не приймає `http://127.0.0.1` як Redirect URI)*
  * `LOGIN_REDIRECT_URL=http://localhost:8001/`
* **Ізоляція кук сесій:** оскільки бекенд і фронтенд працюють на різних портах, переконайтеся, що у `Backend/Backend/settings.py` встановлено унікальні імена cookie:
  ```python
  SESSION_COOKIE_NAME = "api_sessionid"
  CSRF_COOKIE_NAME = "api_csrftoken"
  ```

</details>

### 2. Запуск Frontend (Web UI)
* Відкрийте нову вкладку терміналу та перейдіть у папку фронтенду: `cd Frontend`
* Створіть віртуальне середовище: `python -m venv .venv`
* Активуйте віртуальне середовище:
  * **Windows:** `.\.venv\Scripts\activate`
  * **macOS / Linux:** `source .venv/bin/activate`
* Налаштуйте змінні середовища: створіть `.env` із `.env.example`, впишіть `SECRET_KEY` та перевірте, що `BACKEND_API_URL=http://localhost:8000/api/v1/` (без цієї змінної кнопка входу веде на бекенд на Render).
* Встановіть залежності: `pip install -r requirements.txt` та `pip install -r requirements-dev.txt` *(переконайтеся, що `pre-commit install` уже виконано в корені репозиторію)*.
* Застосуйте міграції (для внутрішніх таблиць сесій Django): `python manage.py migrate`
* Запустіть сервер розробки на іншому порту: `python manage.py runserver 8001`
* *Клієнтський вебзастосунок доступний за адресою: `http://localhost:8001/` (використовуйте саме `localhost`, а не `127.0.0.1`, щоб коректно працювали cookie та редірект після входу через Microsoft).*

### 3. Локальна авторизація та тестові дані

1. **Локальний вхід (без Microsoft):** на сторінці логіну фронтенду оберіть потрібну роль у блоці **«Локальне тестування (Dev Login)»** — система автоматично створить тестову сесію.
2. **Демонстраційні дані:** щоб заповнити базу початковим розкладом, аудиторіями та бронюваннями (працює лише при `DEBUG=True`), виконайте з папки `Backend`:

    ```bash
      python manage.py seed_demo
    ```

Скрипт [`Backend/api/management/commands/seed_demo.py`](Backend/api/management/commands/seed_demo.py) синхронізує тестові дані з обліковими записами для локального входу:

| Роль          | Email                         | Призначення / Приклад користувача |
|:--------------|:------------------------------|:----------------------------------|
| **Студент**   | `demo.student@example.com`    | Андрій Петренко, група ІПЗ-31     |
| **Викладач**  | `demo.teacher@example.com`    | Олена Коваль                      |
| **Диспетчер** | `demo.dispatcher@example.com` | Марія Шевченко                    |

> **Примітка щодо безпеки:** Dev Login призначений лише для локальної розробки та демонстрації. У продакшені (`DEBUG=False`) ендпоінт `/auth/dev-login/` повертає `403 Forbidden`, якщо явно не задано `ALLOW_DEV_LOGIN=True` (основний вхід на живому сайті — через Microsoft Entra ID).

## Розгортання на Render (Deployment)
Проєкт розгортається на Render як зв'язка з трьох ресурсів: бази даних PostgreSQL та двох вебсервісів.

### Порядок розгортання

1. **База даних PostgreSQL (`unispace-db-v2`):** створіть інстанс PostgreSQL на Render і скопіюйте **Internal Database URL** — він підставляється у змінну `DATABASE_URL` бекенду.
2. **Вебсервіси (`unispace` та `unispace-front`):** створіть два окремі **Web Service** з такими параметрами:

| Компонент                       | Root Directory | Build Command                                                                                                       | Start Command                                    |
|:--------------------------------|:---------------|:--------------------------------------------------------------------------------------------------------------------|:-------------------------------------------------|
| **Backend (`unispace`)**        | `Backend`      | `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput` | `gunicorn Backend.wsgi:application --timeout 45` |
| **Frontend (`unispace-front`)** | `Frontend`     | `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput` | `gunicorn Frontend.wsgi:application`             |

<details>
<summary><strong>Змінні середовища для Backend (<code>unispace</code>)</strong></summary>

| Змінна                | Приклад / Значення                                            | Призначення                                                      |
|:----------------------|:--------------------------------------------------------------|:-----------------------------------------------------------------|
| `PYTHON_VERSION`      | `3.12.0`                                                      | Версія Python на Render                                          |
| `SECRET_KEY`          | `<ваш-унікальний-секретний-ключ>`                             | Секретний ключ Django                                            |
| `DEBUG`               | `False`                                                       | Вимкнення режиму налагодження в продакшені                       |
| `ALLOW_DEV_LOGIN`     | `True`                                                        | Дозволяє Dev Login на Render для демонстрації та тестування      |
| `ALLOWED_HOSTS`       | `unispace-wtf6.onrender.com`                                  | Дозволений хост бекенду                                          |
| `DATABASE_URL`        | `<Internal Database URL>`                                     | Рядок підключення до `unispace-db`                               |
| `MS_TENANT_ID`        | `<Directory/Tenant ID>`                                       | Ідентифікатор організації в Microsoft Entra ID                   |
| `MS_CLIENT_ID`        | `<Application/Client ID>`                                     | Ідентифікатор застосунку в Microsoft Entra ID                    |
| `MS_CLIENT_SECRET`    | `<Client Secret/Value>`                                       | Секретний ключ застосунку в Microsoft Entra ID                   |
| `MS_REDIRECT_URI`     | `https://unispace-wtf6.onrender.com/auth/microsoft/callback/` | Callback URL — має збігатися з Redirect URI у Microsoft Entra ID |
| `LOGIN_REDIRECT_URL`  | `https://unispace-front.onrender.com/`                        | Адреса фронтенду, куди користувач повертається після входу       |
| `EMAIL_HOST`          | `smtp-relay.brevo.com`                                        | SMTP-сервер Brevo                                                |
| `EMAIL_PORT`          | `587`                                                         | Порт TLS для SMTP                                                |
| `EMAIL_HOST_USER`     | `<логін-smtp-brevo>`                                          | Логін SMTP-акаунта Brevo                                         |
| `EMAIL_HOST_PASSWORD` | `<smtp-ключ-brevo>`                                           | SMTP-ключ Brevo                                                  |
| `DEFAULT_FROM_EMAIL`  | `UniSpace <unispace.notifications@gmail.com>`                 | Адреса відправника, підтверджена в Brevo                         |
| `FRONTEND_BASE_URL`   | `https://unispace-front.onrender.com`                         | Базовий URL фронтенду для посилань у листах                      |

</details>

<details>
<summary><strong>Змінні середовища для Frontend (<code>unispace-front</code>)</strong></summary>

| Змінна            | Приклад / Значення                           | Призначення                                            |
|:------------------|:---------------------------------------------|:-------------------------------------------------------|
| `PYTHON_VERSION`  | `3.12.0`                                     | Версія Python на Render                                |
| `SECRET_KEY`      | `<ваш-унікальний-секретний-ключ>`            | Секретний ключ Django                                  |
| `DEBUG`           | `False`                                      | Вимкнення режиму налагодження в продакшені             |
| `ALLOWED_HOSTS`   | `unispace-front.onrender.com`                | Дозволений хост фронтенду                              |
| `BACKEND_API_URL` | `https://unispace-wtf6.onrender.com/api/v1/` | Адреса REST API бекенду, до якого звертається фронтенд |

</details>

> **Що обов'язково перевірити після створення сервісів:**
> 1. Додайте значення `MS_REDIRECT_URI` (`https://unispace-wtf6.onrender.com/auth/microsoft/callback/`) у **Redirect URIs** застосунку на порталі Microsoft Entra ID — інакше вхід через Microsoft не спрацює.
> 2. Перевірте, що `BACKEND_API_URL` у фронтенді вказує на активний бекенд із `/api/v1/` наприкінці, а `LOGIN_REDIRECT_URL` — на адресу фронтенду.

## Документація та артефакти

| Категорія                | Посилання                                                                                                                                                                                                                                                                                                                                                                             |
|:-------------------------|:--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **API (Code-First)**     | [Вихідний код](Backend/api/) *(ізольований Django-додаток)* · [OpenAPI YAML](docs/api/openapi-generated.yaml) · [Дизайн API](docs/api/api-design.md) · [Атрибути якості](docs/api/quality-attributes.md) · [Swagger UI Index](docs/api/index.html)                                                                                                                                    |
| **Архітектура**          | [High-Level Design](docs/architecture/high-level-design.md) · [Матриця простежуваності](docs/architecture/traceability-matrix.md) · [Модель даних](docs/architecture/data-model.md) · [Модель загроз STRIDE](docs/architecture/threat-model.md) · [ADR](docs/architecture/decisions/) · [UML](docs/architecture/uml/)                                                                 |
| **Вимоги**               | [FR та NFR](docs/requirements/requirements.md) · [User Stories](docs/requirements/user-stories.md) · [RTM](docs/requirements/rtm.md)                                                                                                                                                                                                                                                  |
| **Проєкт та релізи**     | [Опис проєкту](Project-Description.md) · [Статут команди](TeamCharter.md) · [Прогрес](docs/code-quality/progress.md) · [Changelog](CHANGELOG.md) *(Release Please на основі Conventional Commits)* · [Frontend `pyproject.toml`](Frontend/pyproject.toml)                                                                                                                             |
| **Якість та надійність** | [DORA Summary](docs/ci-cd/dora-summary.md) · [Metrics Raw](docs/ci-cd/metrics-raw.md) · [Code Review](docs/code-quality/review-report.md) · [Static Analysis](docs/code-quality/static-analysis.md) · [SonarQube Report](docs/refactoring/sonarcloud-report.md) · [Scavenger Hunt](docs/reliability/scavenger-hunt.md) · [Reliability Report](docs/reliability/reliability-report.md) |
| **Тестування**           | [Стратегія](docs/testing/testing-strategy.md) · [Журнал налагодження](docs/testing/debugging-log.md) · [План тестування](docs/validation/test-plan.md) · [Журнал оглядів](docs/validation/review-log.md) · [Unit](Backend/api/tests/unit/) · [Integration](Backend/api/tests/integration/) · [Reliability](Backend/api/tests/reliability/)                                            |

<details>
<summary><strong>Деталі про OpenAPI, Pre-commit та підхід до тестування</strong></summary>

* **OpenAPI:** контракт генерується автоматично через `drf-spectacular` на основі коду.
* **Pre-commit hooks:** перед комітом автоматично запускаються `black`, `flake8` та сканер секретів `gitleaks` ([`.pre-commit-config.yaml`](.pre-commit-config.yaml); деталі — у [звіті зі статичного аналізу](docs/code-quality/static-analysis.md)).
* **Тестування та покриття:** розробка за принципами **TDD**; для бізнес-правил використовуються **Mutmut** та **Hypothesis**. Покриття вимірюється автоматично в CI (мінімальний поріг — **75%**, актуальне значення — на бейджі `coverage` та в GitHub Actions Summary). Усі тести запускаються виключно через `pytest`.

</details>

<details>
<summary><strong>Команди для запуску тестів (pytest) та оновлення OpenAPI</strong></summary>

```bash
cd Backend

# Запуск усіх тестів
python -m pytest

# Перевірка покриття з генерацією HTML-звіту (htmlcov/)
python -m pytest --cov=api --cov-branch --cov-report=html

# Ручне оновлення специфікації OpenAPI
python manage.py spectacular --file docs/api/openapi-generated.yaml
```

</details>

## Демонстрації, захист та рефлексія

* **Фінальний звіт проєкту:** [Final Report](Labs/final-report.md)
* **Проміжний захист (відеодемо):** демонстрація роботи системи наживо для студента, викладача й диспетчера (4–5 хв) — [`Labs/midterm-presentation.txt`](Labs/midterm-presentation.txt)
* **Відео процесу TDD (Лаб №6):** індивідуальні записи у файлах `video_[ім'я].txt` в папці [`Labs/Lab06/`](Labs/Lab06/)
* **Звіти інших лабораторних:** відеозвіти для `Labs/Lab01/` – `Labs/Lab10/` розташовані у відповідних папках у файлах `video_[ім'я].txt`
* **Індивідуальні рефлексії:** [Дар'я Мельник](Labs/reflection_daria_melnyk.md) · [Ольга Михайлик](Labs/reflection_olha_mykhailyk.md) · [Анастасія Трекурова](Labs/reflection_anastasiia_trekurova.md) · [Ксенія Тимохина](Labs/reflection_kseniia_tymokhyna.md) · [Дар'я Спіріна](Labs/reflection_daria_spirina.md)

## Робочий процес
Ми дотримуємося стратегії гілкування **GitHub Flow**:

1. **Створення гілки:** відгалуження від актуальної `main` (наприклад, `feat/room-search` або `fix/conflict-detection`).
2. **Коміти:** невеликі логічні зміни за стандартом **Conventional Commits** (наприклад, `feat: add room availability check`).
3. **Pull Request:** відкриття PR у гілку `main`.
4. **Автоматичні перевірки (CI):** проходження GitHub Actions (`black`, `flake8`, `bandit`) та тестів із покриттям не нижче **75%** *(деталі роботи пайплайну див. нижче)*.
5. **Огляд коду (Code Review):** схвалення (*Approve*) мінімум від 1 учасниці команди (для важливих документів — перегляд усією командою).
6. **Злиття (Squash and Merge):** додавання коду в `main` відбувається **виключно** методом *Squash and merge* — усі проміжні коміти об'єднуються в один із назвою заголовка PR, що зберігає чисту історію для релізів.
7. **Автоматизація релізів (Release Please):** після злиття в `main` екшн `release-please` аналізує коміти, оновлює версію та `CHANGELOG.md` і створює Release PR; його затвердження формує тег і реліз на GitHub.

<details>
<summary><strong>Деталі CI-пайплайну та оптимізації</strong></summary>

* **PR лише з документацією:** важкі перевірки умовно пропускаються, але перевірка простежуваності зберігається.
* **Повний прогін та бейджі:** на кожен push у `main` запускається повний набір перевірок, а при злитті CI автоматично оновлює гілку `badges` для актуального бейджа покриття в шапці `README.md`.
* **Оптимізація (DORA, Лабораторна 10):** пайплайн підтримує `concurrency` для уникнення черг, збалансовані тайм-аути та стійкість до мережевих збоїв під час завантаження артефактів.

</details>

## Інформація про команду
| Учасниця                | GitHub                                                 | Постійні ролі                                                                                                                                                                                                               |
|:------------------------|:-------------------------------------------------------|:----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Дар'я Мельник**       | [@DarkHeavenAngel](https://github.com/DarkHeavenAngel) | Супроводжувач репо, Керівник якості, Керівник архітектури, Backend Lead, Керівник прототипу, Керівник тестування, Менеджер оглядів, Менеджер релізу, Інженер надійності, Проєктувальник покращень                           |
| **Ольга Михайлик**      | [@plusikkk](https://github.com/plusikkk)               | Супроводжувач СІ, Керівник простежуваності, Integration Lead, Керівник якості, Керівник інтеграції, Аналітик якості, Інженер з тестування, Тестувальник надійності, Аналітик даних CI/CD                                    |
| **Анастасія Трекурова** | [@stacytrek](https://github.com/stacytrek)             | Керівник документації, Стратег тестування, Відповідальний за документацію, Керівник рефакторингу                                                                                                                            |
| **Ксенія Тимохина**     | [@XenonTim](https://github.com/XenonTim)               | Керівник трекера завдань, Керівник вимог, Керівник UML, API Design Lead, Рецензент коду, Керівник налагодження, Планувальник тестів, Аналітик коду, Аналітик DORA                                                           |
| **Дар'я Спіріна**       | [@Hedgehog-blue](https://github.com/Hedgehog-blue)     | Керівник опису проєкту, Керівник функціональних вимог, Керівник моделі даних і загроз, Quality Lead, Аналітик безпеки, Керівник тестових дублерів, Рецензент ШІ-коду, Дослідник ризиків, Аналітик відмов, Інженер конвеєра  |

> **Примітка щодо використання ШІ:** Штучний інтелект використовувався для написання інструкцій із локального запуску й розгортання на Render, а також для структурування, редагування та візуального оформлення `README.md`. Усі наведені описи, команди, параметри та конфігурації перевірені й верифіковані командою розробників.
