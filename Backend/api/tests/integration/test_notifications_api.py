"""
Тести перегляду внутрішніх сповіщень у вебзастосунку (FR-015, FR-016):
GET /api/v1/notifications/, POST /api/v1/notifications/{id}/read/, POST /api/v1/notifications/read-all/.

Критерій приймання FR-015 і FR-016 - «користувач може переглянути адресоване йому сповіщення у вебзастосунку»;
кожен бачить і змінює лише власні сповіщення (SEC-001).
FR-015 у RTM простежується через US-07, тому тести сповіщень про зміну аудиторії позначено US-07,
як і решту тестів FR-015.

Примітка щодо використання ШІ: тести згенеровано ШІ (Claude) за FR-015 і FR-016;
переглянуто й запущено авторкою PR (Ольга Михайлик).
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from api.models import Notification

from ..conftest import at

pytestmark = pytest.mark.django_db


def notify(user, message="Сповіщення", type="room_changed", minutes_ago=0, is_read=False):
    notification = Notification.objects.create(user=user, type=type, message=message, is_read=is_read)
    if minutes_ago:
        created_at = timezone.now() - timedelta(minutes=minutes_ago)
        Notification.objects.filter(pk=notification.pk).update(created_at=created_at)
    return notification


def list_notifications(client, **params):
    return client.get(reverse("notification-list"), params)


def read(client, notification_id):
    return client.post(reverse("notification-read", args=[notification_id]))


# --- Перегляд (FR-015, FR-016) ---


@pytest.mark.req("US-07")
def test_student_sees_room_change_notification_after_teacher_moves_lesson(
    api_client, teacher, student, make_booking, other_room
):
    # Arrange: викладач переносить заняття групи студента
    booking = make_booking(at(10), at(11, 30))
    api_client.force_authenticate(user=teacher)
    change = api_client.post(
        reverse("booking-change-room", args=[booking.id]), {"room_id": str(other_room.id)}, format="json"
    )
    assert change.status_code == status.HTTP_200_OK

    # Act
    api_client.force_authenticate(user=student)
    response = list_notifications(api_client)

    # Assert
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["unread_count"] == 1
    [item] = body["notifications"]
    assert item["type"] == "room_changed"
    assert item["is_read"] is False
    assert other_room.number in item["message"]


@pytest.mark.req("FR-016")
def test_teacher_sees_conflict_notification(api_client, teacher):
    # Arrange
    notify(teacher, "Накладка в аудиторії 1-225", type="conflict_detected")
    api_client.force_authenticate(user=teacher)

    # Act
    [item] = list_notifications(api_client).json()["notifications"]

    # Assert
    assert (item["type"], item["message"]) == ("conflict_detected", "Накладка в аудиторії 1-225")


@pytest.mark.req("US-07")
def test_list_is_newest_first_with_unread_filter_and_paging(api_client, student):
    # Arrange
    old = notify(student, "старе", minutes_ago=30, is_read=True)
    middle = notify(student, "середнє", minutes_ago=10)
    new = notify(student, "нове")
    api_client.force_authenticate(user=student)

    # Act
    everything = list_notifications(api_client).json()
    unread = list_notifications(api_client, unread="true").json()
    second_page = list_notifications(api_client, limit=1, offset=1).json()

    # Assert
    assert [n["id"] for n in everything["notifications"]] == [str(new.id), str(middle.id), str(old.id)]
    assert [n["id"] for n in unread["notifications"]] == [str(new.id), str(middle.id)]
    assert [n["id"] for n in second_page["notifications"]] == [str(middle.id)]
    assert everything["unread_count"] == unread["unread_count"] == second_page["unread_count"] == 2


@pytest.mark.req("US-07")
def test_invalid_paging_returns_400(api_client, student):
    api_client.force_authenticate(user=student)

    response = list_notifications(api_client, limit=0)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error"]["details"][0]["field"] == "limit"


# --- Позначення прочитаними ---


@pytest.mark.req("US-07")
def test_marking_notification_read_is_idempotent(api_client, student):
    # Arrange
    notification = notify(student)
    api_client.force_authenticate(user=student)

    # Act
    first = read(api_client, notification.id)
    second = read(api_client, notification.id)

    # Assert
    assert first.status_code == second.status_code == status.HTTP_200_OK
    assert first.json()["is_read"] is True
    notification.refresh_from_db()
    assert notification.is_read
    assert list_notifications(api_client).json()["unread_count"] == 0


@pytest.mark.req("US-07")
def test_read_all_marks_only_own_notifications(api_client, student, teacher):
    # Arrange
    notify(student)
    notify(student, minutes_ago=5)
    notify(student, is_read=True)
    foreign = notify(teacher)
    api_client.force_authenticate(user=student)

    # Act
    response = api_client.post(reverse("notification-read-all"))

    # Assert
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"updated": 2, "unread_count": 0}
    assert not Notification.objects.filter(user=student, is_read=False).exists()
    foreign.refresh_from_db()
    assert not foreign.is_read


# --- Доступ (SEC-001) ---


@pytest.mark.req("SEC-001")
def test_user_cannot_see_or_read_someone_elses_notifications(api_client, student, teacher):
    # Arrange
    foreign = notify(teacher, "Накладка", type="conflict_detected")
    api_client.force_authenticate(user=student)

    # Act
    listed = list_notifications(api_client).json()
    marked = read(api_client, foreign.id)

    # Assert: чуже сповіщення не видно і не можна змінити - 404, ніби його немає
    assert listed == {"notifications": [], "unread_count": 0}
    assert marked.status_code == status.HTTP_404_NOT_FOUND
    foreign.refresh_from_db()
    assert not foreign.is_read


@pytest.mark.req("SEC-001")
def test_anonymous_user_cannot_use_notifications(api_client, student):
    notification = notify(student)

    assert list_notifications(api_client).status_code == status.HTTP_403_FORBIDDEN
    assert read(api_client, notification.id).status_code == status.HTTP_403_FORBIDDEN
    assert api_client.post(reverse("notification-read-all")).status_code == status.HTTP_403_FORBIDDEN
    notification.refresh_from_db()
    assert not notification.is_read
