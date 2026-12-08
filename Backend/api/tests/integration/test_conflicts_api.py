"""
Тести звіту про конфлікти імпорту (US-09, FR-013) і їх розв'язання диспетчером (FR-014):
GET /api/v1/conflicts/, GET /api/v1/conflicts/{id}/alternatives/ і POST /api/v1/conflicts/{id}/resolve/.

Конфлікт моделюється так, як його створює імпорт із САЗ: перше заняття тримає аудиторію, друге на той самий
час лишилося без бронювання. Тести працюють зі справжньою PostgreSQL (накладки перевіряє ExclusionConstraint).

Примітка щодо використання ШІ: тести згенеровано ШІ (Claude) за US-09, FR-013 і FR-014;
переглянуто й запущено авторкою PR (Ольга Михайлик), доповнено Мельник Дар'єю.
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework import status

from api.models import AuditLog, Booking, Conflict, Lesson, Room

from ..conftest import at

pytestmark = pytest.mark.django_db


@pytest.fixture
def conflict(make_booking, make_lesson, other_teacher, room):
    """Перше заняття заброньоване в room, друге (іншого викладача) на той самий час - без бронювання."""
    first = make_booking(at(10), at(11, 30)).lesson
    second = make_lesson(at(10), at(11, 30), lesson_teacher=other_teacher)
    return Conflict.objects.create(
        first_lesson=first, second_lesson=second, room=room, overlap_start=at(10), overlap_end=at(11, 30)
    )


def list_conflicts(client, **params):
    return client.get(reverse("conflict-list"), params)


def resolve(client, conflict, lesson, room, **extra):
    payload = {"lesson_id": str(lesson.id), "room_id": str(room.id), **extra}
    return client.post(reverse("conflict-resolve", args=[conflict.id]), payload, format="json")


def active_room(lesson):
    booking = Booking.objects.filter(lesson=lesson, status=Booking.BookingStatus.ACTIVE).first()
    return booking.room if booking else None


# --- Звіт про конфлікти (US-09, FR-013) ---


@pytest.mark.req("US-09")
def test_dispatcher_sees_conflict_with_room_time_groups_and_teachers(api_client, dispatcher, conflict, room):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = list_conflicts(api_client)

    # Assert
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["message"] is None
    [item] = body["conflicts"]
    assert item["status"] == "open"
    assert item["room"]["id"] == str(room.id)
    assert item["first_lesson"]["teacher"] == "Тестовий Викладач"
    assert item["first_lesson"]["room"]["id"] == str(room.id)
    assert item["second_lesson"]["teacher"] == "Інший Викладач"
    assert item["second_lesson"]["group"] == "ІПЗ-3"
    assert item["second_lesson"]["booking_id"] is None
    assert item["second_lesson"]["room"] is None


@pytest.mark.req("US-09")
def test_clean_import_shows_no_conflicts_message(api_client, dispatcher):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = list_conflicts(api_client)

    # Assert
    assert response.json() == {"conflicts": [], "message": "Конфліктів не виявлено"}


@pytest.mark.req("US-09")
def test_resolved_conflicts_are_hidden_by_default_but_can_be_listed(api_client, dispatcher, conflict):
    # Arrange
    conflict.status = Conflict.ConflictStatus.RESOLVED
    conflict.save(update_fields=["status"])
    api_client.force_authenticate(user=dispatcher)

    # Act / Assert
    assert list_conflicts(api_client).json()["conflicts"] == []
    assert len(list_conflicts(api_client, status="resolved").json()["conflicts"]) == 1
    assert len(list_conflicts(api_client, status="all").json()["conflicts"]) == 1


@pytest.mark.req("US-09")
def test_invalid_status_filter_returns_400(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)

    response = list_conflicts(api_client, status="maybe")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "status"


@pytest.mark.req("SEC-001")
@pytest.mark.parametrize("role", ["anonymous", "student", "teacher"])
def test_only_dispatcher_can_view_and_resolve_conflicts(api_client, student, teacher, conflict, other_room, role):
    # Arrange
    if role != "anonymous":
        api_client.force_authenticate(user=student if role == "student" else teacher)

    # Act
    listed = list_conflicts(api_client)
    resolved = resolve(api_client, conflict, conflict.second_lesson, other_room)

    # Assert
    assert listed.status_code == status.HTTP_403_FORBIDDEN
    assert resolved.status_code == status.HTTP_403_FORBIDDEN
    conflict.refresh_from_db()
    assert conflict.status == Conflict.ConflictStatus.OPEN


# --- Підбір аудиторії для розв'язання (FR-014) ---


def alternatives(client, conflict, lesson, **params):
    url = reverse("conflict-alternatives", args=[conflict.id])
    return client.get(url, {"lesson_id": str(lesson.id), **params})


@pytest.mark.req("FR-014")
def test_alternatives_skip_conflict_room_busy_small_and_other_building_rooms(
    api_client, dispatcher, conflict, make_booking, other_room
):
    # Arrange: other_room зайнята на цей час, одна аудиторія замала, ще одна - в іншому корпусі
    make_booking(at(10), at(11, 30), booking_room=other_room)
    free = Room.objects.create(building="1", number="1-227", capacity=35)
    Room.objects.create(building="1", number="1-228", capacity=10)
    Room.objects.create(building="2", number="2-101", capacity=60)
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = alternatives(api_client, conflict, conflict.second_lesson)

    # Assert
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert [room["id"] for room in body["rooms"]] == [str(free.id)]
    assert (body["building"], body["expanded"], body["message"]) == ("1", False, None)


@pytest.mark.req("FR-014")
def test_alternatives_expand_to_other_buildings_when_own_building_is_full(
    api_client, dispatcher, conflict, make_booking, other_room
):
    # Arrange
    make_booking(at(10), at(11, 30), booking_room=other_room)
    far = Room.objects.create(building="2", number="2-101", capacity=60)
    api_client.force_authenticate(user=dispatcher)

    # Act
    own_building = alternatives(api_client, conflict, conflict.first_lesson).json()
    expanded = alternatives(api_client, conflict, conflict.first_lesson, expand="true").json()

    # Assert
    assert own_building["rooms"] == []
    assert "Спробуйте інші корпуси" in own_building["message"]
    assert [room["id"] for room in expanded["rooms"]] == [str(far.id)]


@pytest.mark.req("FR-014")
def test_alternatives_for_wrong_lesson_resolved_or_unknown_conflict_are_rejected(
    api_client, dispatcher, conflict, make_lesson
):
    # Arrange
    api_client.force_authenticate(user=dispatcher)
    stranger = make_lesson(at(14), at(15, 30))

    # Act / Assert
    wrong_lesson = alternatives(api_client, conflict, stranger)
    assert wrong_lesson.status_code == status.HTTP_400_BAD_REQUEST
    assert wrong_lesson.json()["error"]["details"][0]["field"] == "lesson_id"
    missing_lesson = api_client.get(reverse("conflict-alternatives", args=[conflict.id]))
    assert missing_lesson.status_code == status.HTTP_400_BAD_REQUEST
    unknown = api_client.get(
        reverse("conflict-alternatives", args=["00000000-0000-0000-0000-000000000000"]),
        {"lesson_id": str(stranger.id)},
    )
    assert unknown.status_code == status.HTTP_404_NOT_FOUND
    conflict.status = Conflict.ConflictStatus.RESOLVED
    conflict.save(update_fields=["status"])
    assert alternatives(api_client, conflict, conflict.second_lesson).status_code == status.HTTP_409_CONFLICT


@pytest.mark.req("SEC-001")
@pytest.mark.parametrize("role", ["anonymous", "student", "teacher"])
def test_only_dispatcher_can_look_for_conflict_rooms(api_client, student, teacher, conflict, role):
    if role != "anonymous":
        api_client.force_authenticate(user=student if role == "student" else teacher)

    response = alternatives(api_client, conflict, conflict.second_lesson)

    assert response.status_code == status.HTTP_403_FORBIDDEN


# --- Розв'язання конфлікту (FR-014) ---


@pytest.mark.req("FR-014")
def test_lesson_without_booking_gets_new_room_and_conflict_is_resolved(
    api_client, dispatcher, conflict, room, other_room
):
    # Arrange
    api_client.force_authenticate(user=dispatcher)
    second = conflict.second_lesson
    before = (second.subject, second.group_id, second.date, second.start_time, second.end_time)

    # Act
    response = resolve(api_client, conflict, second, other_room, reason="Велика група")

    # Assert
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["status"] == "resolved"
    assert response.json()["second_lesson"]["room"]["id"] == str(other_room.id)
    assert active_room(second) == other_room
    assert active_room(conflict.first_lesson) == room
    log = AuditLog.objects.get(booking__lesson=second)
    assert (log.action, log.previous_room, log.new_room) == ("room_changed", room, other_room)
    assert log.reason == "Велика група"
    second = Lesson.objects.get(pk=second.pk)
    assert (second.subject, second.group_id, second.date, second.start_time, second.end_time) == before


@pytest.mark.req("FR-014")
def test_moving_booked_lesson_frees_conflict_room_for_the_other_lesson(
    api_client, dispatcher, conflict, room, other_room
):
    # Arrange
    api_client.force_authenticate(user=dispatcher)

    # Act: переносимо заняття, яке тримало аудиторію
    response = resolve(api_client, conflict, conflict.first_lesson, other_room)

    # Assert
    assert response.status_code == status.HTTP_200_OK
    assert active_room(conflict.first_lesson) == other_room
    assert active_room(conflict.second_lesson) == room
    assert AuditLog.objects.filter(action="room_changed", previous_room=room, new_room=other_room).count() == 1


@pytest.mark.req("FR-014")
def test_new_room_busy_at_that_time_returns_409_and_changes_nothing(
    api_client, dispatcher, conflict, make_booking, other_room
):
    # Arrange: інше заняття вже займає other_room на той самий час
    make_booking(at(10), at(11, 30), booking_room=other_room)
    bookings_before = Booking.objects.count()
    api_client.force_authenticate(user=dispatcher)

    # Act
    response = resolve(api_client, conflict, conflict.second_lesson, other_room)

    # Assert
    assert response.status_code == status.HTTP_409_CONFLICT
    assert Booking.objects.count() == bookings_before
    assert not AuditLog.objects.exists()
    conflict.refresh_from_db()
    assert conflict.status == Conflict.ConflictStatus.OPEN


@pytest.mark.req("FR-014")
def test_invalid_resolution_requests_are_rejected(api_client, dispatcher, conflict, room, other_room, make_lesson):
    # Arrange
    api_client.force_authenticate(user=dispatcher)
    stranger = make_lesson(at(14), at(15, 30))
    unavailable = type(room).objects.create(building="1", number="1-999", capacity=50, is_available=False)

    # Act / Assert
    not_in_conflict = resolve(api_client, conflict, stranger, other_room)
    assert not_in_conflict.status_code == status.HTTP_400_BAD_REQUEST
    assert not_in_conflict.json()["error"]["details"][0]["field"] == "lesson_id"
    same_room = resolve(api_client, conflict, conflict.first_lesson, room)
    assert same_room.status_code == status.HTTP_400_BAD_REQUEST
    assert same_room.json()["error"]["details"][0]["field"] == "room_id"
    assert resolve(api_client, conflict, conflict.second_lesson, unavailable).status_code == status.HTTP_409_CONFLICT
    missing_room = api_client.post(
        reverse("conflict-resolve", args=[conflict.id]),
        {"lesson_id": str(conflict.second_lesson.id), "room_id": "00000000-0000-0000-0000-000000000000"},
        format="json",
    )
    assert missing_room.status_code == status.HTTP_400_BAD_REQUEST
    conflict.refresh_from_db()
    assert conflict.status == Conflict.ConflictStatus.OPEN


@pytest.mark.req("FR-014")
def test_resolved_or_unknown_conflict_cannot_be_resolved_again(api_client, dispatcher, conflict, other_room):
    # Arrange
    api_client.force_authenticate(user=dispatcher)
    assert resolve(api_client, conflict, conflict.second_lesson, other_room).status_code == status.HTTP_200_OK

    # Act / Assert
    again = resolve(api_client, conflict, conflict.second_lesson, other_room)
    assert again.status_code == status.HTTP_409_CONFLICT
    unknown = api_client.post(
        reverse("conflict-resolve", args=["00000000-0000-0000-0000-000000000000"]),
        {"lesson_id": str(conflict.second_lesson.id), "room_id": str(other_room.id)},
        format="json",
    )
    assert unknown.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.req("FR-014")
def test_conflict_alternatives_expanded_empty_and_resolve_edge_errors(
    api_client, dispatcher, room, other_room, make_lesson
):
    first_lesson = make_lesson(at(10), at(11, 30))
    second_lesson = make_lesson(at(10), at(11, 30))
    conflict = Conflict.objects.create(
        room=room,
        first_lesson=first_lesson,
        second_lesson=second_lesson,
        overlap_start=at(10),
        overlap_end=at(11, 30),
    )

    # Робимо іншу аудиторію недоступною, щоб не було жодної вільної навіть при expand=true (рядок 840)
    other_room.is_available = False
    other_room.save(update_fields=["is_available"])

    api_client.force_authenticate(user=dispatcher)

    # 1. expand=true і немає вільних аудиторій у жодному корпусі (рядок 840)
    alt_response = api_client.get(
        reverse("conflict-alternatives", args=[conflict.id]),
        {"lesson_id": str(first_lesson.id), "expand": "true"},
    )
    assert alt_response.status_code == status.HTTP_200_OK
    assert alt_response.json()["rooms"] == []
    assert "в жодному корпусі" in alt_response.json()["message"]

    # 2. Неіснуючий lesson_id при розв'язанні конфлікту (рядок 875)
    missing_lesson_response = api_client.post(
        reverse("conflict-resolve", args=[conflict.id]),
        {"lesson_id": str(uuid.uuid4()), "room_id": str(room.id), "reason": "Перевірка"},
        format="json",
    )
    assert missing_lesson_response.status_code == status.HTTP_400_BAD_REQUEST

    # 3. Недоступна аудиторія при розв'язанні конфлікту (рядок 880)
    unavailable_room_response = api_client.post(
        reverse("conflict-resolve", args=[conflict.id]),
        {"lesson_id": str(first_lesson.id), "room_id": str(other_room.id), "reason": "Перевірка"},
        format="json",
    )
    assert unavailable_room_response.status_code == status.HTTP_409_CONFLICT

    # 4. Неіснуючий room_id при валідному lesson_id (рядок 875)
    missing_room_response = api_client.post(
        reverse("conflict-resolve", args=[conflict.id]),
        {"lesson_id": str(first_lesson.id), "room_id": str(uuid.uuid4()), "reason": "Перевірка"},
        format="json",
    )
    assert missing_room_response.status_code == status.HTTP_400_BAD_REQUEST

    # 5. Невалідне тіло запиту (рядок 875: serializer.is_valid() == False)
    invalid_payload_response = api_client.post(
        reverse("conflict-resolve", args=[conflict.id]),
        {},
        format="json",
    )
    assert invalid_payload_response.status_code == status.HTTP_400_BAD_REQUEST
