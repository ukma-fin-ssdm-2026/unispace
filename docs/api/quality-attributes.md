# Атрибути якості API — UniSpace

---

## 1. Мета та контекст

Цей документ визначає вимірювані цілі якості для REST API UniSpace, критерії їхнього виконання та спосіб перевірки на рівні інтеграційних, навантажувальних і безпекових тестів.

**Пов'язані артефакти проєкту:**
* **Вимоги та простежуваність:** [`requirements.md`](../requirements/requirements.md), [`rtm.md`](../requirements/rtm.md) (`PERF-001`, `PERF-002`, `REL-001`, `REL-002`, `SEC-001`–`SEC-003`, `USAB-001`)
* **Контракт і специфікація API:** [`api-design.md`](./api-design.md), [`openapi-generated.yaml`](./openapi-generated.yaml)
* **Надійність і тестування:** [`reliability-report.md`](../reliability/reliability-report.md), [`testing-strategy.md`](../testing/testing-strategy.md), [`test-plan.md`](../validation/test-plan.md) та набір тестів [`Backend/api/tests/`](../../Backend/api/tests/) (`pytest` на базі PostgreSQL)

---

## 2. Основні атрибути якості

Для REST API UniSpace основними атрибутами якості є:

| Атрибут                                                 | Фокус у UniSpace                                                             |
|---------------------------------------------------------|------------------------------------------------------------------------------|
| **Продуктивність (Performance)**                        | Швидке завантаження розкладу та стабільна робота при паралельних запитах     |
| **Надійність і цілісність даних (Reliability)**         | Захист від накладок бронювань, атомарність операцій і безпечний імпорт САЗ   |
| **Безпека (Security)**                                  | Рольовий контроль доступу (RBAC), безпечний вхід та append-only аудит        |
| **Зручність використання API та валідація (Usability)** | Чітка валідація вхідних даних, єдиний формат помилок і коректні межі запитів |
| **Підтримуваність (Maintainability)**                   | Чиста архітектура, покриття автотестами та актуальна OpenAPI-схема           |

Для системи бронювання аудиторій пріоритет мають **цілісність даних**, **контроль доступу** та **передбачувана обробка помилкових запитів**.

---

## 3. Вимірювані цілі та сценарії якості

| ID / Атрибут                   | Стимул та ціль                                                                      | Очікуваний результат                                                                                            | Умова провалу                                                                 | Вимога та перевірка                                                                                                                                                                                                     |
|--------------------------------|-------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **`QA-01`**<br>Performance     | 100 одночасних користувачів переглядають тижневий розклад на наборі з 300 аудиторій | Завантаження сторінки за `≤ 500 мс` (`p95` не перевищує 500 мс)                                                 | `p95 > 500 мс`                                                                | `PERF-001` · Навантажувальний тест ([`test_schedule_performance.py`](../../Backend/api/tests/reliability/test_schedule_performance.py))                                                                                 |
| **`QA-02`**<br>Reliability     | 10 паралельних запитів намагаються забронювати одну аудиторію на один часовий слот  | Створюється не більше одного активного бронювання на слот, решта відхиляються                                   | Створено два або більше активних бронювань на один слот                       | `REL-001` · Конкурентний тест ([`test_concurrent_bookings.py`](../../Backend/api/tests/integration/test_concurrent_bookings.py))                                                                                        |
| **`QA-03`**<br>Security        | Користувач із роллю `student` виконує API-запит, що змінює стан бронювання          | Усі write-операції бронювання повертають `HTTP 403 Forbidden`                                                   | Хоча б одна write-операція виконується або повертає `2xx`                     | `SEC-001` · Authorization test ([`test_sec001_write_access.py`](../../Backend/api/tests/integration/test_sec001_write_access.py))                                                                                       |
| **`QA-04`**<br>Validation      | Клієнт передає невалідний query parameter або request body                          | 100% невалідних параметрів повертають контрольовану `HTTP 4xx` відповідь у форматі `ErrorResponseSerializer`    | Невалідний запит приймається як валідний або спричиняє `HTTP 500`             | `USAB-001` · Автотести валідації ([`test_serializers.py`](../../Backend/api/tests/unit/test_serializers.py), [`test_pagination_limits.py`](../../Backend/api/tests/reliability/test_pagination_limits.py)) / Swagger UI |
| **`QA-05`**<br>Maintainability | До Code-First API додається або змінюється endpoint чи параметри запиту/відповіді   | 100% актуальних endpoint'ів відображаються в [`openapi-generated.yaml`](./openapi-generated.yaml) та Swagger UI | Endpoint відсутній у специфікації або реалізація й документація не збігаються | Генерація OpenAPI (`drf-spectacular`), тести схеми ([`test_views.py`](../../Backend/api/tests/integration/test_views.py)) та CI                                                                                         |

---

## 4. Trade-offs Analysis

| Дилема                             | Пріоритет                       | Обґрунтування                                                                                                                                                                                                                                                            |
|------------------------------------|---------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Reliability vs Performance**     | `Reliability > Performance`     | Перевірка конфліктів і використання транзакцій можуть збільшувати час виконання операції бронювання, але запобігання подвійним бронюванням важливіше за мінімальну затримку write-операцій                                                                               |
| **Security vs Performance**        | `Security > Performance`        | Перевірка автентифікації, ролі користувача та його дозволів створює додаткову обробку API-запиту. Для операцій, які змінюють бронювання, контроль доступу має вищий пріоритет                                                                                            |
| **Maintainability vs Scalability** | `Maintainability > Scalability` | UniSpace є навчальним проєктом з обмеженим очікуваним навантаженням. Тому перевага надається простій архітектурі Django + PostgreSQL, Code-First API та автоматично згенерованій документації замість передчасного ускладнення системи для горизонтального масштабування |

---

## 5. Перевірка валідації (історичний звіт Lab04 та поточна перевірка)

Наведені нижче табличні результати є історичним звітом ручної перевірки контракту API на етапі Lab04, а не результатами повторного ручного прогону поточної реалізації. З моменту Lab04 контракт API суттєво оновився: зокрема, `POST /api/v1/bookings/` приймає `room_id` і `lesson_id` (UUID), а поля `start_time`, `end_time` і `title` більше не є вхідними полями `BookingCreateSerializer`. Актуальна обробка невалідних запитів (`400 Bad Request` / `404 Not Found` без `500`, включно з межами пагінації `limit` до 200 та валідацією параметрів/тіл запитів) перевіряється автоматизованими тестами (`test_serializers.py`, `test_views.py`, `test_pagination_limits.py` та інтеграційними тестами ендпоінтів).

| Endpoint                             | Перевірка (етап Lab04)         | Очікуваний результат | Фактичний результат | Статус            |
|--------------------------------------|--------------------------------|----------------------|---------------------|-------------------|
| `POST /api/v1/bookings/`             | Валідний request body          | HTTP 201             | HTTP 201            | PASS (історичний) |
| `POST /api/v1/bookings/`             | `room_id=0`                    | HTTP 400             | HTTP 400            | PASS (історичний) |
| `POST /api/v1/bookings/`             | `start_time >= end_time`       | HTTP 400             | HTTP 400            | PASS (історичний) |
| `POST /api/v1/bookings/`             | Відсутнє обов'язкове поле      | HTTP 400             | HTTP 400            | PASS (історичний) |
| `POST /api/v1/bookings/`             | `title` довший за 100 символів | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/`                 | Валідні параметри              | HTTP 200             | HTTP 200            | PASS (історичний) |
| `GET /api/v1/rooms/`                 | `limit=-1`                     | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/`                 | `offset=-1`                    | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/`                 | `capacity=0`                   | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/available-slots/` | Валідні `room_id` та `date`    | HTTP 200             | HTTP 200            | PASS (історичний) |
| `GET /api/v1/rooms/available-slots/` | Відсутній `room_id`            | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/available-slots/` | `room_id=0`                    | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/rooms/available-slots/` | Неправильний формат `date`     | HTTP 400             | HTTP 400            | PASS (історичний) |
| `GET /api/v1/users/me/bookings/`     | Валідний `limit`               | HTTP 200             | HTTP 200            | PASS (історичний) |
| `GET /api/v1/users/me/bookings/`     | `limit=0`                      | HTTP 400             | HTTP 400            | PASS (історичний) |
| `DELETE /api/v1/bookings/{id}/`      | Валідний позитивний `id`       | HTTP 204             | HTTP 204            | PASS (історичний) |
| `DELETE /api/v1/bookings/{id}/`      | `id=0`                         | HTTP 404             | HTTP 404            | PASS (історичний) |

На етапі Lab04 задокументовані перевірки завершувалися контрольованими відповідями 4xx без HTTP 500; для поточної версії API контрольованість відповідей на помилкові вхідні дані підтверджується автотестами.

---

## 6. Поточний стан реалізації

API проєкту працює з реальною базою даних PostgreSQL (у CI використовується сервіс `postgres:16`), а всі ключові бізнес-правила, обмеження цілісності та нефункціональні вимоги підтверджені автоматизованими тестами.

### Функціональна логіка, імпорт та валідація
* **Імпорт розкладу САЗ (`POST /api/v1/sync/`, команда `import_saz`):** підтримує збережені HTML-сторінки та файли `.docx`, тоді як старий формат `.doc` відхиляється з порадою зберегти як `.docx`. Некоректні часові слоти, межі `rowspan`/`colspan`/тижнів або помилки парсингу не змінюють наявні дані, а блокування викладачів у межах транзакції імпорту виконується у відсортованому порядку.
* **Пошук аудиторій та доменні правила:** фільтрація `GET /api/v1/rooms/` підтримує `capacity`, `building`, `search` (за номером аудиторії), `projector_working`, `has_computers` та пагінацію `limit`/`offset`. Доменні інваріанти інтервалів і місткості перевірено модульними та property-based тестами ([test_booking_rules.py](../../Backend/api/tests/unit/test_booking_rules.py), [test_booking_properties.py](../../Backend/api/tests/unit/test_booking_properties.py)).
* **Сповіщення та email-розсилки (`FR-015` / `US-07`):** підтверджено тестами [test_notifications.py](../../Backend/api/tests/unit/test_notifications.py), [test_email_notifications.py](../../Backend/api/tests/integration/test_email_notifications.py), [test_in_app_notifications.py](../../Backend/api/tests/integration/test_in_app_notifications.py), [test_send_room_change_emails.py](../../Backend/api/tests/integration/test_send_room_change_emails.py), [test_notifications_api.py](../../Backend/api/tests/integration/test_notifications_api.py) та [test_email_delivery_time.py](../../Backend/api/tests/reliability/test_email_delivery_time.py). Внутрішні сповіщення створюються лише при успішному перенесенні, листи надсилаються через `transaction.on_commit()` після коміту лише активним студентам групи починаючи з `SEMESTER_START_DATE` (якщо задано), містять локальний час і посилання з `room_id`, а збій SMTP лише логується і не скасовує перенесення.

### Безпека та контроль доступу (`SEC-001`, `SEC-003`)
* **Рольова модель та ізоляція даних:** `IsTeacherOrDispatcher` перевіряє автентифікацію та ролі `teacher` і `dispatcher` (для анонімних користувачів і студентів повертається `HTTP 403`). Реалізовано керування ролями диспетчером (`GET /api/v1/users/`, `PATCH /api/v1/users/{id}/`) із забороною змінювати власну роль (`409`) та оновленням лише поля `role`, обмеження доступу до внутрішніх сповіщень (`404` для чужих записів та ідемпотентне позначення прочитаними), логів синхронізації й дисциплін студента, захист суперюзера та `is_staff` у `UserAdmin`, а також трасування `X-Request-ID` / `error.request_id` (`RequestIdMiddleware`, [test_request_id.py](../../Backend/api/tests/unit/test_request_id.py), [test_request_id_api.py](../../Backend/api/tests/integration/test_request_id_api.py)).
* **Вимірювана перевірка `SEC-001` (`QA-03`):** підтверджено тестом [test_sec001_write_access.py](../../Backend/api/tests/integration/test_sec001_write_access.py) — усі 3 write-ендпоінти бронювань (`POST /bookings/`, `DELETE /bookings/{id}/`, `POST /bookings/{id}/change/`) для студента й аноніма (6 з 6 спроб) повертають `403`, а бронювання, журнал аудиту й сповіщення лишаються без змін.
* **Автентифікація Microsoft та зіставлення викладачів:** вхід через Microsoft (`api/auth_views.py`, `api/services/microsoft_auth.py`) покрито тестами [test_microsoft_auth.py](../../Backend/api/tests/integration/test_microsoft_auth.py) та [test_microsoft_auth_reliability.py](../../Backend/api/tests/reliability/test_microsoft_auth_reliability.py) (прив'язка існуючого акаунта за поштою, перевірка хоста `MS_REDIRECT_URI` і відмова `503 AUTH_NOT_CONFIGURED` при некоректному `MS_REDIRECT_URI`, явний таймаут MSAL, обробка мережевих збоїв без `500` та санітизація помилок без витоку `error_description` / Trace ID), а `/auth/dev-login/` вимкнено при `ALLOW_DEV_LOGIN=False`. Окремо реалізовано ([saz_teacher_links.py](../../Backend/api/services/saz_teacher_links.py), міграція `0006_saz_teacher_link.py`, [test_saz_teacher_links.py](../../Backend/api/tests/integration/test_saz_teacher_links.py)) явне зіставлення тимчасових викладачів САЗ (`@saz.invalid`) із підтвердженими акаунтами Microsoft без автоматичного злиття за ПІБ — з атомарним перенесенням занять і сповіщень, збереженням історії `AuditLog`, блокуванням цільового викладача з `select_for_update(no_key=True)` (щоб не блокувати перевірки зовнішніх ключів під час імпорту) та перевіркою прав диспетчера/суперюзера.
* **Незмінність журналу аудиту (`SEC-003`):** перевірено тестами [test_audit_log.py](../../Backend/api/tests/unit/test_audit_log.py) та [test_audit_log_api.py](../../Backend/api/tests/integration/test_audit_log_api.py) на рівні моделі/менеджера Django (`save()`, `delete()`, `update()`), API (`405` на модифікацію) та тригера PostgreSQL `api_auditlog_append_only` (міграція `0005`), який блокує `UPDATE`/`DELETE` навіть в обхід ORM (raw SQL або `_raw_delete()`).

### Надійність і цілісність даних (`REL-001`, `REL-002`, `HTTP 409`)
* **Конфлікти цілісності (`HTTP 409 CONFLICT`):** перевірено автотестами на реальній PostgreSQL (зокрема завдяки `ExclusionConstraint`):
  * накладка бронювань в одній аудиторії, повторне активне бронювання того самого заняття та бронювання недоступної аудиторії ([test_bookings_crud.py](../../Backend/api/tests/integration/test_bookings_crud.py));
  * зміна аудиторії на зайняту (початкове бронювання зберігається), зміна аудиторії скасованого бронювання та спроба скасувати заняття, що вже завершилося ([test_bookings_crud.py](../../Backend/api/tests/integration/test_bookings_crud.py));
  * підбір альтернатив і попередня пара для скасованого бронювання ([test_room_alternatives.py](../../Backend/api/tests/integration/test_room_alternatives.py), [test_booking_previous_lesson.py](../../Backend/api/tests/integration/test_booking_previous_lesson.py));
  * видалення аудиторії з бронюваннями ([test_rooms_crud.py](../../Backend/api/tests/integration/test_rooms_crud.py)), дублювання вибору дисципліни студентом ([test_student_disciplines_api.py](../../Backend/api/tests/integration/test_student_disciplines_api.py)), спроба змінити власну роль диспетчером ([test_users_api.py](../../Backend/api/tests/integration/test_users_api.py)) та конфліктні/невалідні запити розв'язання конфліктів імпорту ([test_conflicts_api.py](../../Backend/api/tests/integration/test_conflicts_api.py)).
* **Конкурентність та доступність БД (`REL-001`):** [test_concurrent_bookings.py](../../Backend/api/tests/integration/test_concurrent_bookings.py) перевіряє 10 паралельних запитів на бронювання одного слота (один `201` і дев'ять `409`) та 5 одночасних перенесень у ту саму аудиторію (один `200` і чотири `409`), [test_saz_import.py](../../Backend/api/tests/integration/test_saz_import.py) та [test_saz_teacher_links.py](../../Backend/api/tests/integration/test_saz_teacher_links.py) — паралельний імпорт САЗ (зокрема зі зворотним порядком рядків і паралельним зіставленням викладачів у детермінованому порядку блокувань) без дублювання даних, [test_booking_concurrency_errors.py](../../Backend/api/tests/reliability/test_booking_concurrency_errors.py) — перетворення збоїв `40P01` і `40001` на `409` без приховування інших помилок БД, а [test_health.py](../../Backend/api/tests/reliability/test_health.py) — статуси `200` і `503` для `/api/v1/health/`.
* **Стійкість до помилок та відкат змін (`REL-002`):** підтверджено тестами [test_saz_import.py](../../Backend/api/tests/integration/test_saz_import.py), [test_import_saz_command.py](../../Backend/api/tests/integration/test_import_saz_command.py), [test_saz_time.py](../../Backend/api/tests/reliability/test_saz_time.py), [test_boundaries.py](../../Backend/api/tests/reliability/test_boundaries.py), [test_error_handling.py](../../Backend/api/tests/reliability/test_error_handling.py), [test_external_failure.py](../../Backend/api/tests/reliability/test_external_failure.py), [test_microsoft_auth_reliability.py](../../Backend/api/tests/reliability/test_microsoft_auth_reliability.py) та [test_saz_teacher_links.py](../../Backend/api/tests/integration/test_saz_teacher_links.py): невалідні файли (`.doc`, некоректні `rowspan`/`colspan`/тижні, невалідний час) або збій БД під час імпорту чи зіставлення викладача обробляються контрольовано (журнал синхронізації зі статусом `failed` або відкат транзакції), попередні дані зберігаються без змін, активні диспетчери отримують сповіщення `sync_failed`, а мережеві збої Microsoft OAuth не призводять до `500`.

### Продуктивність (`PERF-001` / `QA-01`)
* **Навантажувальне тестування розкладу:** підтверджено тестом [test_schedule_performance.py](../../Backend/api/tests/reliability/test_schedule_performance.py) на реальній PostgreSQL для набору з 300 аудиторій, 10 академічних груп із тижневим розкладом і 100 студентів: усі 100 запитів `GET /api/v1/schedule/` повертають `200 OK` із коректною кількістю занять, а `p95` часу відповіді становить `~205.5 мс` (при ліміті `≤ 500 мс`). У тесті використано пул із 4 паралельних потоків, щоб уникнути штучного блокування на GIL в одному процесі `pytest` та ліміту `max_connections` PostgreSQL.

Отже, автоматизовані тести та перевірки на реальній PostgreSQL підтверджують цільові сценарії якості (`QA-01`–`QA-05` та пов'язані вимоги надійності, безпеки й продуктивності) для актуального стану API.

---
> **Використання ШІ:** ШІ-асистент використовувався для допомоги зі структуруванням документа, оформленням розділів і таблиць, формулюванням вимірюваних критеріїв якості та підготовкою сценаріїв перевірки, а також для оновлення опису під актуальний стан реалізації, зіставлення викладачів САЗ і результати автоматизованих тестів.
> Усі критерії та результати перевірки були звірені Quality Lead (Спіріною Дарʼєю) з актуальними вимогами UniSpace та реалізацією API, а фінальну актуалізацію документа за поточним кодом і результатами виконання `pytest` провела Мельник Дар’я.
