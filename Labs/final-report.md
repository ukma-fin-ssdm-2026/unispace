# Фінальний звіт проєкту UniSpace

Команда: Дар'я Мельник, Ольга Михайлик, Ксенія Тимохина, Анастасія Трекурова, Дар'я Спіріна.
Репозиторій: [ukma-fin-ssdm-2026/unispace](https://github.com/ukma-fin-ssdm-2026/unispace). Стан на дедлайн: `main` після злиття всіх PR команди.

UniSpace — шар керування аудиторним фондом поверх САЗ: диспетчер імпортує розклад, система створює бронювання аудиторій, викладач може перенести заняття в іншу вільну аудиторію без накладок, а студенти й викладачі дізнаються про зміни. Опис і структуру репозиторію наведено в [README](../README.md).

## 1. Що зроблено

Вимоги — у [`requirements.md`](../docs/requirements/requirements.md) і [`user-stories.md`](../docs/requirements/user-stories.md), стан кожної — у [RTM](../docs/requirements/rtm.md).

- **Усі 10 користувацьких історій (US-01…US-10) і всі 20 функціональних вимог (FR-001…FR-020) реалізовано та покрито автоматичними тестами.** Перевірка простежуваності в CI ([`check_traceability.py`](../Backend/scripts/check_traceability.py)) не має жодної вимоги без тестів: розділ `requirements_without_tests` у [`traceability.toml`](../Backend/traceability.toml) порожній.
- **Ключові можливості:** вхід через Microsoft Entra ID і ролі (студент, викладач, диспетчер); керування користувачами й ролями; імпорт розкладу зі збереженої сторінки САЗ або файлу Word `.docx`; виявлення й розв'язання конфліктів імпорту; розклад за роллю; довідник аудиторій із фільтрами; підбір вільних аудиторій і перенесення заняття із захистом від накладок на рівні PostgreSQL; блок «Попередня пара» для викладача; скасування бронювання; сповіщення (email студентам через SMTP і сповіщення в застосунку); журнал аудиту, захищений від зміни й видалення навіть в обхід застосунку; зв'язування викладачів, імпортованих із САЗ, з їхніми акаунтами Microsoft.
- **Усі 8 нефункціональних вимог автоматизовано:** PERF-001 (p95 розкладу ≤ 500 мс для 100 студентів), PERF-002, REL-001 (10 паралельних бронювань — успішне лише одне), REL-002, SEC-001, SEC-002, SEC-003 (аудит не можна змінити чи видалити, записи старші за 12 місяців зберігаються), USAB-001.

**Що не встигли:**

- **Сповіщення про конфлікти лише в застосунку.** Опис проєкту передбачав і лист викладачам; FR-016 виконано через внутрішні сповіщення, а email для конфліктів не встигли.
- **Пошук вільних слотів аудиторії є лише в API** (`GET /api/v1/rooms/available-slots/`, протестовано), у вебінтерфейсі його немає.

## 2. Як запустити і перевірити

- **Розгорнута система:** [Web UI на Render](https://unispace-front.onrender.com/login/), [Swagger живого бекенду](https://unispace-wtf6.onrender.com/api/docs/), [статична специфікація OpenAPI](https://ukma-fin-ssdm-2026.github.io/unispace/).
- **Тестові облікові записи для демо:** на сторінці входу блок «Локальне тестування (Dev Login)» дає вхід без Microsoft під роллю студента, викладача чи диспетчера; на Render його ввімкнено змінною `ALLOW_DEV_LOGIN` для демонстрації. Демо-користувачі: `demo.student@example.com`, `demo.teacher@example.com`, `demo.dispatcher@example.com` (команда `seed_demo`).
- **Локальний запуск:** розділ «Інструкція із запуску (Локально)» у [README](../README.md): бекенд (`Backend/`, PostgreSQL через `DATABASE_URL`, `python manage.py migrate`, `python manage.py seed_demo`, `runserver`) і фронтенд (`Frontend/`) на окремих портах.
- **Тести:** `cd Backend && python -m pytest -q` (потрібна PostgreSQL).

## 3. Докази якості

| Що | Результат | Посилання |
|---|---|---|
| CI | Обов'язкові перевірки на кожен PR: тести, тести надійності, простежуваність, black, flake8, bandit, pip-audit, актуальність OpenAPI, SonarQube Quality Gate | [прогони CI на `main`](https://github.com/ukma-fin-ssdm-2026/unispace/actions/workflows/ci.yml?query=branch%3Amain+is%3Asuccess), [`ci.yml`](../.github/workflows/ci.yml) |
| Тести й покриття | Прогін 08.12.2026: 615 тестів, усі проходять; покриття 98% (рядки 2260/2298, гілки 514/536), 100% у 22 з 29 модулів; поріг CI — 75% | [`testing-strategy.md`](../docs/testing/testing-strategy.md), [тест-план](../docs/validation/test-plan.md) |
| SonarQube Cloud | Рефакторинг Лаб 8: Security Rating **C → A** (12 проблем → 0); Reliability, Maintainability, Duplications — A до і після; Quality Gate — обов'язкова перевірка PR | [`sonarcloud-report.md`](../docs/refactoring/sonarcloud-report.md) |
| Реліз | SemVer через release-please і Conventional Commits; останній реліз **v0.10.0** | [Releases](https://github.com/ukma-fin-ssdm-2026/unispace/releases), [`CHANGELOG.md`](../CHANGELOG.md) |
| Надійність | Усі 9 ризиків (REL-H01…H09) виправлено, серверні — з тестами; health check `GET /api/v1/health/` | [`reliability-report.md`](../docs/reliability/reliability-report.md) |
| CI/CD | DORA за 155 запусками: CFR 0,65%, MTTR 42 хв; процедура релізу й діагностика невдалого CI | [`dora-summary.md`](../docs/ci-cd/dora-summary.md), [`release-procedure.md`](../docs/ci-cd/release-procedure.md), [`ci-triage.md`](../docs/ci-cd/ci-triage.md) |
| Безпека й архітектура | STRIDE-модель загроз, ADR, матриця простежуваності архітектури | [`threat-model.md`](../docs/architecture/threat-model.md), [`decisions/`](../docs/architecture/decisions/) |

## 4. Відомі обмеження

- **Імпорт із САЗ лише вручну.** САЗ не має API і показує розклад після входу, тому диспетчер завантажує збережену сторінку або файл факультету; старий формат `.doc` треба спершу зберегти як `.docx`.
- **Викладачів із САЗ зв'язують із Microsoft вручну.** У САЗ немає пошти викладача, тож імпорт створює тимчасовий акаунт `saz-teacher-…@saz.invalid`, а адміністратор зіставляє його з реальним акаунтом у Django-адмінці ([`saz-teacher-linking.md`](../docs/reliability/saz-teacher-linking.md)). До зіставлення сповіщення про конфлікти не доходять до самого викладача.
- **Dev Login увімкнено на Render** для демо — для реального використання його треба вимкнути (`ALLOW_DEV_LOGIN=False`).
- **Журнал аудиту** не захищений від власника таблиці чи superuser PostgreSQL (вимкнення тригера, `TRUNCATE`) — це залишковий ризик з [`threat-model.md`](../docs/architecture/threat-model.md).
- **Фронтенд не має автоматичних тестів**, тож інтерфейс і клієнтські виправлення надійності (REL-H01…H03) перевірені лише вручну.

**Що зробили б далі:** email викладачам про конфлікти; пошук вільних слотів у вебінтерфейсі; E2E-тести фронтенду; вимкнення Dev Login у продакшені; автоматичний імпорт, якщо САЗ отримає API.

## 5. Хто що зробив

- **Дар'я Мельник** ([@DarkHeavenAngel](https://github.com/ukma-fin-ssdm-2026/unispace/pulls?q=is%3Apr+author%3ADarkHeavenAngel)) — інфраструктура CI/CD й розгортання на Render, Dev Login, сторінки «Розклад» і дашборд, зв'язування викладачів САЗ з акаунтами Microsoft, навантажувальний тест PERF-001 і тести до 98% покриття, синхронізація документації: [#365](https://github.com/ukma-fin-ssdm-2026/unispace/pull/365), [#398](https://github.com/ukma-fin-ssdm-2026/unispace/pull/398), [#412](https://github.com/ukma-fin-ssdm-2026/unispace/pull/412), [#437](https://github.com/ukma-fin-ssdm-2026/unispace/pull/437), [#439](https://github.com/ukma-fin-ssdm-2026/unispace/pull/439).
- **Ольга Михайлик** ([@plusikkk](https://github.com/ukma-fin-ssdm-2026/unispace/pulls?q=is%3Apr+author%3Aplusikkk)) — RTM і перевірка простежуваності, імпорт розкладу із САЗ (HTML і Word), конфлікти імпорту, сповіщення в застосунку, захист і зберігання аудит-логу (SEC-003), блок «Попередня пара», тести надійності й метрики CI/CD: [#402](https://github.com/ukma-fin-ssdm-2026/unispace/pull/402), [#403](https://github.com/ukma-fin-ssdm-2026/unispace/pull/403), [#404](https://github.com/ukma-fin-ssdm-2026/unispace/pull/404), [#405](https://github.com/ukma-fin-ssdm-2026/unispace/pull/405), [#409](https://github.com/ukma-fin-ssdm-2026/unispace/pull/409).
- **Ксенія Тимохина** ([@XenonTim](https://github.com/ukma-fin-ssdm-2026/unispace/pulls?q=is%3Apr+author%3AXenonTim)) — UML і діаграма компонентів, керування користувачами й ролями (API і сторінка), аналітика DORA: [#83](https://github.com/ukma-fin-ssdm-2026/unispace/pull/83), [#87](https://github.com/ukma-fin-ssdm-2026/unispace/pull/87), [#372](https://github.com/ukma-fin-ssdm-2026/unispace/pull/372), [#438](https://github.com/ukma-fin-ssdm-2026/unispace/pull/438).
- **Анастасія Трекурова** ([@stacytrek](https://github.com/ukma-fin-ssdm-2026/unispace/pulls?q=is%3Apr+author%3Astacytrek)) — email-сповіщення про зміну аудиторії, рефакторинг і мутаційне тестування, звіт про надійність, сторінки «Аудиторії» та «Журнал аудиту», `request_id` у помилках: [#343](https://github.com/ukma-fin-ssdm-2026/unispace/pull/343), [#401](https://github.com/ukma-fin-ssdm-2026/unispace/pull/401), [#423](https://github.com/ukma-fin-ssdm-2026/unispace/pull/423), [#425](https://github.com/ukma-fin-ssdm-2026/unispace/pull/425), [#427](https://github.com/ukma-fin-ssdm-2026/unispace/pull/427).
- **Дар'я Спіріна** ([@Hedgehog-blue](https://github.com/ukma-fin-ssdm-2026/unispace/pulls?q=is%3Apr+author%3AHedgehog-blue)) — модель даних і модель загроз, атрибути якості, поріг покриття в CI, тест конкурентних бронювань REL-001, демо-дані, пропуск важких CI-jobs для PR з документацією, процедура релізу й діагностика невдалого CI: [#91](https://github.com/ukma-fin-ssdm-2026/unispace/pull/91), [#92](https://github.com/ukma-fin-ssdm-2026/unispace/pull/92), [#176](https://github.com/ukma-fin-ssdm-2026/unispace/pull/176), [#253](https://github.com/ukma-fin-ssdm-2026/unispace/pull/253), [#260](https://github.com/ukma-fin-ssdm-2026/unispace/pull/260), [#374](https://github.com/ukma-fin-ssdm-2026/unispace/pull/374).

---

> **Примітка щодо використання ШІ:** чернетку звіту підготовлено з допомогою ШІ (Claude) за історією комітів, RTM і звітами з `docs/`; команда перевірила факти й посилання.
