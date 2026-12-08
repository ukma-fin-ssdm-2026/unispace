"""
Тести CRUD бронювань: створення, перегляд, скасування і зміна аудиторії
(FR-011, FR-012, FR-015, FR-017, FR-020, SEC-001): TP-04, TP-06, TP-12.

Накладки перевіряє ExclusionConstraint у PostgreSQL, тому тести працюють зі справжньою базою (див. conftest.py).

Примітка щодо використання ШІ: тести написано з допомогою ШІ (Claude) за api/views.py;
запуск `pytest` локально і в CI виконує автор PR.
"""

import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from rest_framework import status

from api.models import AuditLog, Booking, Notification
from api.services import bookings as booking_service

from api.tests.conftest import at

pytestmark = pytest.mark.django_db

UNKNOWN_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


@pytest.fixture(autouse=True)
def morning_of_lesson_day(monkeypatch):
    """«Зараз» - 20.10.2026 06:00 UTC (09:00 за Києвом): заняття, що починається о 10:00, ще не почалося."""
    monkeypatch.setattr(booking_service, "_now", lambda: at(6))


# ==========================================
# Хелпери (Допоміжні функції)
# ==========================================


def create_booking(client, lesson, room):
    payload = {"lesson_id": str(lesson.id), "room_id": str(room.id)}
    return client.post(reverse("booking-list-create"), payload, format="json")


def change_room(client, booking, room, **extra):
    payload = {"room_id": str(room.id), **extra}
    return client.post(reverse("booking-change-room", args=[booking.id]), payload, format="json")

    # ==========================================
    # Створення бронювань (POST)
    # ==========================================


@pytest.mark.req("US-03")
def test_create_booking_with_invalid_payload_returns_400(api_client, teacher):
    api_client.force_authenticate(user=teacher)

    response = api_client.post(reverse("booking-list-create"), {"lesson_id": "not-a-uuid"}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.req("US-03")
def test_teacher_creates_booking_for_own_lesson(api_client, teacher, room, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = create_booking(api_client, lesson, room)

    assert response.status_code == status.HTTP_201_CREATED
    booking = Booking.objects.get(lesson=lesson)
    assert response.json()["id"] == str(booking.id)
    assert response.json()["status"] == "active"
    assert booking.room == room
    assert booking.user == teacher
    assert booking.source == Booking.BookingSource.MANUAL


@pytest.mark.req("US-03")
def test_dispatcher_creates_booking_for_any_lesson(api_client, dispatcher, room, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=dispatcher)

    response = create_booking(api_client, lesson, room)

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.req("SEC-001")
def test_teacher_cannot_book_foreign_lesson(api_client, other_teacher, room, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=other_teacher)

    response = create_booking(api_client, lesson, room)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Booking.objects.filter(lesson=lesson).exists()


@pytest.mark.req("SEC-001")
def test_student_cannot_create_booking(api_client, student, room, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=student)

    response = create_booking(api_client, lesson, room)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Booking.objects.filter(lesson=lesson).exists()


@pytest.mark.req("US-03")
def test_booking_with_unknown_lesson_is_rejected(api_client, teacher, room):
    api_client.force_authenticate(user=teacher)
    payload = {"lesson_id": str(UNKNOWN_ID), "room_id": str(room.id)}

    response = api_client.post(reverse("booking-list-create"), payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "lesson_id"


@pytest.mark.req("US-03")
def test_booking_with_unknown_room_is_rejected(api_client, teacher, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    payload = {"lesson_id": str(lesson.id), "room_id": str(UNKNOWN_ID)}

    response = api_client.post(reverse("booking-list-create"), payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "room_id"


@pytest.mark.req("US-03")
def test_overlapping_booking_in_same_room_returns_409(api_client, teacher, room, make_booking, make_lesson):
    make_booking(at(10), at(11, 30))
    overlapping_lesson = make_lesson(at(11), at(12, 30))
    api_client.force_authenticate(user=teacher)

    response = create_booking(api_client, overlapping_lesson, room)

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error"]["code"] == "CONFLICT"
    assert not Booking.objects.filter(lesson=overlapping_lesson).exists()
    assert Booking.objects.filter(room=room, status=Booking.BookingStatus.ACTIVE).count() == 1


@pytest.mark.req("US-03")
def test_back_to_back_booking_in_same_room_is_allowed(api_client, teacher, room, make_booking, make_lesson):
    make_booking(at(10), at(11))
    next_lesson = make_lesson(at(11), at(12))
    api_client.force_authenticate(user=teacher)

    response = create_booking(api_client, next_lesson, room)

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.req("US-03")
def test_second_active_booking_for_same_lesson_returns_409(api_client, teacher, room, other_room, make_lesson):
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    create_booking(api_client, lesson, room)

    response = create_booking(api_client, lesson, other_room)

    assert response.status_code == status.HTTP_409_CONFLICT
    assert Booking.objects.filter(lesson=lesson).count() == 1


@pytest.mark.req("US-03")
def test_booking_unavailable_room_returns_409(api_client, teacher, room, make_lesson):
    room.is_available = False
    room.save()
    lesson = make_lesson(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = create_booking(api_client, lesson, room)

    assert response.status_code == status.HTTP_409_CONFLICT
    assert not Booking.objects.filter(lesson=lesson).exists()

    # ==========================================
    # Перегляд бронювань (GET)
    # ==========================================


@pytest.mark.req("US-08")
def test_teacher_retrieves_own_booking(api_client, teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.get(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["id"] == str(booking.id)
    assert response.json()["title"] == "Програмна інженерія"


@pytest.mark.req("US-08")
def test_teacher_cannot_retrieve_foreign_booking(api_client, other_teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=other_teacher)

    response = api_client.get(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.req("US-08")
def test_retrieve_unknown_booking_returns_404(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)

    response = api_client.get(reverse("booking-detail", args=[UNKNOWN_ID]))

    assert response.status_code == status.HTTP_404_NOT_FOUND

    # ==========================================
    # Скасування бронювань (DELETE)
    # ==========================================


@pytest.mark.req("US-08", "US-04")
def test_teacher_cancels_own_booking_and_audit_record_is_written(api_client, teacher, room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert booking.status == Booking.BookingStatus.CANCELLED
    record = AuditLog.objects.get(booking=booking)
    assert record.action == "cancelled"
    assert record.user == teacher
    assert record.previous_room == room


@pytest.mark.req("US-08", "US-04")
def test_cancel_twice_does_not_duplicate_audit_record(api_client, teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    api_client.delete(reverse("booking-detail", args=[booking.id]))
    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert AuditLog.objects.filter(booking=booking).count() == 1


@pytest.mark.req("US-08")
def test_cancelled_booking_frees_the_slot(api_client, teacher, room, make_booking, make_lesson):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    api_client.delete(reverse("booking-detail", args=[booking.id]))
    new_lesson = make_lesson(at(10), at(11, 30))

    response = create_booking(api_client, new_lesson, room)

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.req("US-08")
def test_teacher_cannot_cancel_foreign_booking(api_client, other_teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=other_teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert booking.status == Booking.BookingStatus.ACTIVE
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-08")
def test_cancel_unknown_booking_returns_404(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)

    response = api_client.delete(reverse("booking-detail", args=[UNKNOWN_ID]))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.req("US-08")
@pytest.mark.parametrize(
    "offset_from_end, expected_status",
    [
        (-timedelta(hours=1), status.HTTP_204_NO_CONTENT),  # заняття триває - ще не минуло
        (-timedelta(seconds=1), status.HTTP_204_NO_CONTENT),  # за секунду до кінця
        (timedelta(0), status.HTTP_409_CONFLICT),  # рівно в момент завершення
        (timedelta(seconds=1), status.HTTP_409_CONFLICT),
        (timedelta(hours=1), status.HTTP_409_CONFLICT),
    ],
)
def test_cancel_depends_on_whether_lesson_has_ended(
    api_client, teacher, make_booking, monkeypatch, offset_from_end, expected_status
):
    booking = make_booking(at(10), at(11, 30))
    now = booking.end_time + offset_from_end
    monkeypatch.setattr(booking_service, "_now", lambda: now)
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == expected_status


@pytest.mark.req("US-08", "US-04")
def test_cancelling_finished_lesson_keeps_booking_active_and_writes_no_audit(
    api_client, teacher, make_booking, monkeypatch
):
    booking = make_booking(at(10), at(11, 30))
    monkeypatch.setattr(booking_service, "_now", lambda: booking.end_time + timedelta(hours=1))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error"]["code"] == "CONFLICT"
    assert booking.status == Booking.BookingStatus.ACTIVE
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-08")
def test_dispatcher_cannot_cancel_finished_lesson_either(api_client, dispatcher, make_booking, monkeypatch):
    booking = make_booking(at(10), at(11, 30))
    monkeypatch.setattr(booking_service, "_now", lambda: booking.end_time + timedelta(hours=1))
    api_client.force_authenticate(user=dispatcher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == status.HTTP_409_CONFLICT


@pytest.mark.req("US-08")
def test_repeated_cancel_of_already_cancelled_booking_stays_noop_after_lesson_ended(
    api_client, teacher, make_booking, monkeypatch
):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    api_client.delete(reverse("booking-detail", args=[booking.id]))
    monkeypatch.setattr(booking_service, "_now", lambda: booking.end_time + timedelta(hours=1))

    response = api_client.delete(reverse("booking-detail", args=[booking.id]))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert AuditLog.objects.filter(booking=booking).count() == 1

    # ==========================================
    # Зміна аудиторії (POST .../change-room)
    # ==========================================


@pytest.mark.req("US-03", "US-04")
def test_teacher_changes_room_and_audit_record_is_written(api_client, teacher, room, other_room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = change_room(api_client, booking, other_room, reason="Зламався проєктор")

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["room_id"] == str(other_room.id)
    assert booking.room == other_room
    record = AuditLog.objects.get(booking=booking)
    assert record.action == "room_changed"
    assert record.previous_room == room
    assert record.new_room == other_room
    assert record.reason == "Зламався проєктор"


@pytest.mark.req("US-03")
def test_change_room_frees_previous_room(api_client, teacher, room, other_room, make_booking, make_lesson):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    change_room(api_client, booking, other_room)
    new_lesson = make_lesson(at(10), at(11, 30))

    response = create_booking(api_client, new_lesson, room)

    assert response.status_code == status.HTTP_201_CREATED


@pytest.mark.req("US-07")
def test_change_room_notifies_group_members(api_client, teacher, student, other_room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    change_room(api_client, booking, other_room)

    notification = Notification.objects.get(user=student)
    assert notification.type == "room_changed"
    assert "1-226" in notification.message
    assert not notification.is_read


@pytest.mark.req("US-03")
def test_change_to_occupied_room_returns_409_and_keeps_booking(api_client, teacher, room, other_room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    make_booking(at(10), at(11, 30), booking_room=other_room)
    api_client.force_authenticate(user=teacher)

    response = change_room(api_client, booking, other_room)

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_409_CONFLICT
    assert booking.room == room
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-03")
def test_change_to_same_room_returns_400(api_client, teacher, room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = change_room(api_client, booking, room)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-03")
def test_change_to_unknown_room_returns_400(api_client, teacher, room, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    payload = {"room_id": str(UNKNOWN_ID)}

    response = api_client.post(reverse("booking-change-room", args=[booking.id]), payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "room_id"


@pytest.mark.req("US-03")
def test_change_room_of_cancelled_booking_returns_409(api_client, teacher, other_room, make_booking):
    booking = make_booking(at(10), at(11, 30), status=Booking.BookingStatus.CANCELLED)
    api_client.force_authenticate(user=teacher)

    response = change_room(api_client, booking, other_room)

    assert response.status_code == status.HTTP_409_CONFLICT


@pytest.mark.req("SEC-001")
def test_student_cannot_change_room(api_client, student, other_room, make_booking, room):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=student)

    response = change_room(api_client, booking, other_room)

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert booking.room == room


@pytest.mark.req("US-03")
def test_teacher_cannot_change_room_of_foreign_booking(api_client, other_teacher, other_room, make_booking, room):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=other_teacher)

    response = change_room(api_client, booking, other_room)

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert booking.room == room


@pytest.mark.req("US-03")
def test_change_room_of_unknown_booking_returns_404(api_client, dispatcher, room):
    api_client.force_authenticate(user=dispatcher)
    payload = {"room_id": str(room.id)}

    response = api_client.post(reverse("booking-change-room", args=[UNKNOWN_ID]), payload, format="json")

    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.req("US-03")
def test_change_room_with_invalid_payload_returns_400(api_client, teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.post(
        reverse("booking-change-room", args=[booking.id]), {"room_id": "bad-uuid"}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-03")
def test_change_to_unavailable_room_returns_409(api_client, teacher, room, other_room, make_booking):
    other_room.is_available = False
    other_room.save()
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = change_room(api_client, booking, other_room)

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error"]["code"] == "CONFLICT"
    assert booking.room == room
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-08", "US-04")
def test_cancel_reason_is_written_to_audit_record(api_client, teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(
        reverse("booking-detail", args=[booking.id]), {"reason": "Захворів викладач"}, format="json"
    )

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert AuditLog.objects.get(booking=booking).reason == "Захворів викладач"


@pytest.mark.req("US-08", "US-04")
@pytest.mark.parametrize("payload", [None, {}, {"reason": ""}, {"reason": "   "}])
def test_cancel_without_reason_stores_empty_reason(api_client, teacher, make_booking, payload):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]), payload, format="json")

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert AuditLog.objects.get(booking=booking).reason == ""


@pytest.mark.req("US-08", "USAB-001")
@pytest.mark.parametrize("reason", ["х" * 256, ["не рядок"]])
def test_cancel_with_invalid_reason_returns_400_and_keeps_booking(api_client, teacher, make_booking, reason):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]), {"reason": reason}, format="json")

    booking.refresh_from_db()
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert booking.status == Booking.BookingStatus.ACTIVE
    assert not AuditLog.objects.filter(booking=booking).exists()


@pytest.mark.req("US-08", "US-04")
def test_cancel_reason_boundary_255_chars_is_accepted(api_client, teacher, make_booking):
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)

    response = api_client.delete(reverse("booking-detail", args=[booking.id]), {"reason": "х" * 255}, format="json")

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert len(AuditLog.objects.get(booking=booking).reason) == 255
