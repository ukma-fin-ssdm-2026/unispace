"""
Тести імпорту розкладу САЗ (FR-004), ручної синхронізації (FR-005), збереження даних
при невдалій спробі (REL-002) та стійкості до конкурентних запусків (REL-001).
Фікстура: fixtures/saz/schedule_preview.html (анонімізована).

Розклад фікстури (тиждень 1 починається 31.08.2026):
- Пн 8:30 лекція «Алгоритми» тижні 2-4, ауд. 1-223; Пн 10:00 гр.1 тижні 2-3, ауд. 1-225 (гібридно);
- Пн 13:30 гр.2 тижні 2,4 дистанційно; Вт 10:00 лекція і гр.2 в одній ауд. 1-223 тижні 2-3 (накладка);
- Вт 11:40 гр.1 тижні 2-3 в ауд. «10к», якої немає в довіднику.

Примітка щодо використання ШІ: базові тести згенеровано ШІ (Claude) та перевірено автором PR;
тест конкурентного імпорту написала, інтегрувала й перевірила локальним запуском pytest
Мельник Дар'я із використанням ШІ для підготовки шаблону.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from pathlib import Path
from unittest.mock import patch
from threading import Barrier

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, OperationalError, connections
from django.urls import reverse
from rest_framework import status

from api.models import AcademicGroup, Booking, Conflict, Lesson, Notification, Room, SyncLog, User
from api.services.saz_import import import_schedule, run_sync
from api.services.saz_parser import parse_schedule
from api.tests.saz_docx_factory import economics_like_docx

pytestmark = [pytest.mark.django_db, pytest.mark.req("FR-004")]

HTML = (Path(__file__).parent.parent / "fixtures" / "saz" / "schedule_preview.html").read_text(encoding="utf-8")
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SEMESTER_START = date(2026, 9, 1)  # вівторок першого тижня; понеділок тижня 1 - 31.08.2026


@pytest.fixture
def saz_rooms(db):
    """Аудиторії довідника: номер записано в обох уживаних форматах («223» і «1-225»)."""
    return {
        "1-223": Room.objects.create(building="1", number="223", capacity=60),
        "1-225": Room.objects.create(building="1", number="1-225", capacity=30),
    }


def run_import():
    return import_schedule(parse_schedule(HTML), SEMESTER_START)


def test_each_week_becomes_a_lesson_on_the_right_date(saz_rooms):
    # Act
    result = run_import()

    # Assert: 3 + 2 + 2 + 2 + 2 + 2 заняття
    assert result.lessons_created == 13
    lecture = Lesson.objects.filter(subject="Алгоритми", start_time=time(8, 30)).order_by("date")
    assert [lesson.date for lesson in lecture] == [date(2026, 9, 7), date(2026, 9, 14), date(2026, 9, 21)]


def test_groups_and_teachers_are_created_from_schedule(saz_rooms):
    # Act
    result = run_import()

    # Assert
    names = set(AcademicGroup.objects.values_list("name", flat=True))
    assert "Тестова інженерія, 3 р.н. (лекційний потік)" in names
    assert "Тестова інженерія, 3 р.н., група 1" in names
    assert result.teachers_created == 4
    teacher = User.objects.get(full_name="А.А. Альфа")
    assert teacher.role == User.RoleChoices.TEACHER
    assert teacher.email.endswith("@saz.invalid")
    assert not teacher.has_usable_password()


def test_matching_full_name_does_not_link_a_microsoft_account(saz_rooms):
    # Зміна за допомогою ChatGPT: однаковий ПІБ не підтверджує тотожність акаунтів.
    known = User.objects.create(email="alpha@ukma.edu.ua", full_name="А.А. Альфа", role="teacher")

    # Act
    run_import()

    # Assert
    lecture = Lesson.objects.filter(subject="Алгоритми", start_time=time(8, 30))
    assert not lecture.filter(teacher=known).exists()
    assert all(item.teacher.email.endswith("@saz.invalid") for item in lecture)


def test_default_bookings_are_created_only_for_rooms_in_directory(saz_rooms):
    # Act
    result = run_import()

    # Assert: лекція Пн (3) + гр.1 Пн (2) + лекція Вт (2); дистанційні й «10к» без бронювань
    assert result.bookings_created == 7
    assert Booking.objects.filter(source=Booking.BookingSource.SAZ).count() == 7
    assert not Booking.objects.filter(lesson__start_time=time(13, 30)).exists()
    assert result.online_lessons == 2


def test_unknown_room_is_reported_as_warning(saz_rooms):
    # Act
    result = run_import()

    # Assert
    assert "Аудиторію «10к» не знайдено в довіднику: заняття імпортовано без бронювання" in result.warnings
    assert "Рядок 15: Не вдалося розпізнати тижні: за потреби" in result.warnings


def test_overlapping_lessons_in_same_room_are_recorded_as_conflicts(saz_rooms):
    # Act
    result = run_import()

    # Assert: Вт 10:00 лекція і група 2 в ауд. 1-223 у тижні 2 і 3
    assert result.conflicts_created == 2
    conflict = Conflict.objects.order_by("overlap_start").first()
    assert conflict.room == saz_rooms["1-223"]
    assert conflict.status == Conflict.ConflictStatus.OPEN
    assert {conflict.first_lesson.subject, conflict.second_lesson.subject} == {"Бази даних", "Алгоритми"}


@pytest.mark.req("FR-016")
def test_teachers_of_both_lessons_are_notified_about_new_conflict(saz_rooms):
    # Act
    run_import()

    # Assert: кожен із 2 конфліктів сповіщає обох викладачів (аудиторія, дата, час, заняття)
    for conflict in Conflict.objects.select_related("first_lesson__teacher", "second_lesson__teacher"):
        for lesson in (conflict.first_lesson, conflict.second_lesson):
            notes = Notification.objects.filter(user=lesson.teacher, type="conflict_detected")
            assert any("223 (корпус 1)" in note.message for note in notes), f"немає сповіщення для {lesson.teacher}"
    note = Notification.objects.filter(type="conflict_detected").first()
    assert "Алгоритми" in note.message and "Бази даних" in note.message


@pytest.mark.req("FR-016")
def test_repeated_import_does_not_repeat_conflict_notifications(saz_rooms):
    # Arrange
    run_import()
    notifications_before = Notification.objects.filter(type="conflict_detected").count()

    # Act
    run_import()

    # Assert
    assert notifications_before > 0
    assert Notification.objects.filter(type="conflict_detected").count() == notifications_before


def test_repeated_import_creates_no_duplicates(saz_rooms):
    # Arrange
    run_import()
    counts = (Lesson.objects.count(), Booking.objects.count(), Conflict.objects.count(), User.objects.count())

    # Act
    result = run_import()

    # Assert
    assert result.lessons_created == 0
    assert result.lessons_updated == 13
    assert result.bookings_created == 0
    assert (Lesson.objects.count(), Booking.objects.count(), Conflict.objects.count(), User.objects.count()) == counts


def test_reimport_keeps_room_changed_by_teacher(saz_rooms):
    # Arrange: після імпорту заняття перенесли в іншу аудиторію
    run_import()
    booking = Booking.objects.filter(room=saz_rooms["1-225"]).first()
    other = Room.objects.create(building="1", number="1-400", capacity=30)
    booking.room = other
    booking.save()

    # Act
    run_import()

    # Assert
    booking.refresh_from_db()
    assert booking.room == other


@pytest.mark.req("FR-005", "REL-002")
def test_failed_sync_is_logged_and_keeps_previously_imported_data(saz_rooms):
    # Arrange
    run_import()
    lessons_before = Lesson.objects.count()

    # Act: САЗ змінив розмітку (або збережено не ту сторінку)
    log, result = run_sync("<html><body>Сторінка входу</body></html>", SEMESTER_START)

    # Assert
    assert result is None
    assert log.status == SyncLog.SyncStatus.FAILED
    assert "Таблицю розкладу САЗ не знайдено" in log.error_message
    assert log.finished_at is not None
    assert Lesson.objects.count() == lessons_before


@pytest.mark.req("REL-002")
def test_page_with_invalid_colspan_is_logged_as_failed_and_keeps_data(saz_rooms):
    # Arrange (REL-H04): попередній імпорт успішний, нова сторінка має роздутий colspan
    run_import()
    lessons_before = Lesson.objects.count()
    broken = HTML.replace('colspan="4"', 'colspan="1000000"', 1)

    # Act
    log, result = run_sync(broken, SEMESTER_START)

    # Assert: швидка відмова з зрозумілим повідомленням, наявні дані не змінено
    assert result is None
    assert log.status == SyncLog.SyncStatus.FAILED
    assert "Некоректний атрибут colspan" in log.error_message
    assert Lesson.objects.count() == lessons_before


# --- REL-H07: неочікувані збої не лишають журнал у in_progress ---


@pytest.mark.req("REL-002")
@pytest.mark.parametrize("error", [OperationalError("connection lost"), RuntimeError("bug")])
def test_unexpected_error_marks_sync_failed_and_is_reraised(saz_rooms, caplog, error):
    # Arrange: імпорт падає з винятком, якого run_sync не очікує
    with patch("api.services.saz_import.import_schedule", side_effect=error):
        # Act / Assert: помилку не приховано
        with pytest.raises(type(error)):
            run_sync(HTML, SEMESTER_START)

    # Assert: журнал закрито як failed без внутрішніх деталей, деталі - у лозі сервера
    log = SyncLog.objects.get()
    assert log.status == SyncLog.SyncStatus.FAILED
    assert log.error_message == f"Неочікувана помилка імпорту: {type(error).__name__}"
    assert log.finished_at is not None
    assert "Неочікувана помилка імпорту САЗ" in caplog.text
    assert not Lesson.objects.exists()


@pytest.mark.req("REL-002")
def test_original_error_is_kept_when_sync_log_cannot_be_updated(saz_rooms, caplog):
    # Arrange: падає імпорт, а потім і запис статусу failed (база недоступна)
    with patch("api.services.saz_import.import_schedule", side_effect=OperationalError("db down")):
        with patch("django.db.models.query.QuerySet.update", side_effect=DatabaseError("still down")):
            # Act / Assert: назовні - початкова помилка, а не помилка запису журналу
            with pytest.raises(OperationalError, match="db down"):
                run_sync(HTML, SEMESTER_START)

    # Assert
    assert "Не вдалося позначити SyncLog" in caplog.text


# --- POST /api/v1/sync/ ---


def upload(client, content=HTML, **extra):
    data = {"file": SimpleUploadedFile("schedule.html", content.encode("utf-8"), content_type="text/html")}
    data.update(extra)
    return client.post(reverse("sync-trigger"), data, format="multipart")


@pytest.mark.req("FR-005")
def test_dispatcher_imports_schedule_and_sees_result(api_client, dispatcher, saz_rooms):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = upload(api_client, semester_start="2026-09-01")

    # Assert
    body = response.json()
    assert response.status_code == status.HTTP_201_CREATED
    assert body["status"] == "success"
    assert body["summary"]["lessons_created"] == 13
    assert body["summary"]["conflicts_created"] == 2
    assert SyncLog.objects.get(pk=body["id"]).status == SyncLog.SyncStatus.SUCCESS


@pytest.mark.req("FR-005")
def test_dispatcher_imports_faculty_schedule_from_word_file(api_client, dispatcher):
    # Arrange: розклад факультету у форматі Word (.docx), як у ФЕН
    api_client.force_authenticate(user=dispatcher)
    page = SimpleUploadedFile("rozklad.docx", economics_like_docx(), content_type=DOCX_TYPE)

    # Act
    response = api_client.post(
        reverse("sync-trigger"), {"file": page, "semester_start": "2026-09-01"}, format="multipart"
    )

    # Assert: 5 рядків розкладу дають 13 + 13 + 1 + 10 + 1 занять
    body = response.json()
    assert response.status_code == status.HTTP_201_CREATED
    assert body["status"] == "success"
    assert body["summary"]["lessons_created"] == 38
    assert User.objects.filter(full_name="І.Д. Тестенко", role=User.RoleChoices.TEACHER).exists()
    assert AcademicGroup.objects.filter(name__startswith="ТЕСТ1, ТЕСТ2, 1 р.н.").exists()


@pytest.mark.req("REL-002")
def test_old_word_file_returns_failed_sync_with_advice(api_client, dispatcher):
    # Arrange: старий двійковий формат Word (.doc)
    api_client.force_authenticate(user=dispatcher)
    old_word = bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * 512
    page = SimpleUploadedFile("rozklad.doc", old_word, content_type="application/msword")

    # Act
    response = api_client.post(
        reverse("sync-trigger"), {"file": page, "semester_start": "2026-09-01"}, format="multipart"
    )

    # Assert: контрольована відмова з порадою, жодного заняття
    body = response.json()
    assert response.status_code == status.HTTP_201_CREATED
    assert body["status"] == "failed"
    assert "збережіть як .docx" in body["error_message"]
    assert not Lesson.objects.exists()


@pytest.mark.req("FR-005")
def test_unrecognized_page_returns_failed_sync_result(api_client, dispatcher):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = upload(api_client, content="<html>не розклад</html>", semester_start="2026-09-01")

    # Assert
    body = response.json()
    assert response.status_code == status.HTTP_201_CREATED
    assert body["status"] == "failed"
    assert body["summary"] is None
    assert body["error_message"]


@pytest.mark.req("FR-005")
def test_semester_start_is_required(api_client, dispatcher):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = upload(api_client)

    # Assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "semester_start"


@pytest.mark.req("FR-005")
@pytest.mark.parametrize("role", ["teacher", "student"])
def test_only_dispatcher_can_import_schedule(api_client, role):
    # Arrange
    user = User.objects.create(email=f"{role}-sync@ukma.edu.ua", role=role)
    api_client.force_authenticate(user=user)

    # Act
    response = upload(api_client, semester_start="2026-09-01")

    # Assert
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Lesson.objects.exists()


@pytest.mark.req("REL-001")
def test_concurrent_saz_imports_do_not_duplicate_lessons_or_bookings(transactional_db):
    # Створюємо аудиторії з фікстури, щоб імпорт реально створював бронювання та перевіряв їх унікальність.
    Room.objects.create(building="1", number="223", capacity=60)
    Room.objects.create(building="1", number="1-225", capacity=30)

    barrier = Barrier(2)

    def run_worker(_):
        try:
            barrier.wait(timeout=15)
            log, _ = run_sync(HTML, SEMESTER_START)
            return log.status
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(run_worker, range(2)))

    # Обидва запуски або успішно завершуються ідемпотентно, або один коректно логує збій без дублів у БД.
    assert SyncLog.objects.count() == 2
    assert set(statuses).issubset({SyncLog.SyncStatus.SUCCESS, SyncLog.SyncStatus.FAILED})
    assert SyncLog.SyncStatus.SUCCESS in statuses

    # Унікальність занять за source_key та відсутність дубльованих бронювань на одне заняття.
    assert Lesson.objects.count() == 13
    assert Lesson.objects.values("source_key").distinct().count() == 13
    assert Booking.objects.filter(status=Booking.BookingStatus.ACTIVE).count() == 7


@pytest.mark.req("REL-002")
def test_failed_sync_notifies_every_active_dispatcher_with_reason(dispatcher):
    second = User.objects.create(email="dispatcher2@ukma.edu.ua", full_name="Другий Диспетчер", role="dispatcher")
    User.objects.create(email="gone@ukma.edu.ua", full_name="Звільнений", role="dispatcher", is_active=False)

    run_sync("<html><body>Сторінка входу</body></html>", SEMESTER_START)

    notifications = Notification.objects.filter(type="sync_failed")
    assert set(notifications.values_list("user__email", flat=True)) == {dispatcher.email, second.email}
    assert "Таблицю розкладу САЗ не знайдено" in notifications.first().message
    assert "Раніше імпортовані дані збережено" in notifications.first().message


@pytest.mark.req("REL-002")
def test_failed_sync_does_not_notify_teachers_or_students(dispatcher, teacher, student):
    run_sync("<html><body>Сторінка входу</body></html>", SEMESTER_START)

    assert not Notification.objects.filter(user__in=[teacher, student]).exists()


@pytest.mark.req("REL-002")
def test_successful_sync_does_not_create_failure_notification(dispatcher, saz_rooms):
    log, _ = run_sync(HTML, SEMESTER_START)

    assert log.status == SyncLog.SyncStatus.SUCCESS
    assert not Notification.objects.filter(type="sync_failed").exists()


@pytest.mark.req("REL-002")
def test_unexpected_sync_error_still_notifies_dispatchers(dispatcher):
    with patch("api.services.saz_import.import_schedule", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            run_sync(HTML, SEMESTER_START)

    message = Notification.objects.get(user=dispatcher, type="sync_failed").message
    assert "RuntimeError" in message
    assert "boom" not in message  # деталі лишаються лише в журналі сервера


@pytest.mark.req("REL-002")
def test_failure_to_notify_does_not_hide_failed_sync_result(dispatcher):
    with patch(
        "api.services.saz_import.notifications.notify_dispatchers_sync_failed", side_effect=DatabaseError("db down")
    ):
        log, result = run_sync("<html>не розклад</html>", SEMESTER_START)

    assert result is None
    assert log.status == SyncLog.SyncStatus.FAILED


@pytest.mark.req("REL-002")
def test_dispatcher_sees_sync_failure_in_notifications_api(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)
    upload(api_client, content="<html>не розклад</html>", semester_start="2026-09-01")

    response = api_client.get(reverse("notification-list"))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["notifications"][0]["type"] == "sync_failed"
