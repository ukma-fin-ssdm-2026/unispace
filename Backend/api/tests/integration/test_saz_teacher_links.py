"""Явне зіставлення САЗ і Microsoft: дані, повторний імпорт та права доступу.

Примітка щодо використання ШІ: тести підготовлено за допомогою ChatGPT.
Потрібна реальна PostgreSQL; результати запуску фіксуються у PR.
"""

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models.query import QuerySet
from django.urls import reverse

from api.models import AuditLog, Booking, Lesson, Notification, Room, SazTeacherLink, User
from api.services.microsoft_auth import user_from_claims
from api.services.saz_import import import_schedule
from api.services.saz_parser import parse_schedule
from api.services.saz_teacher_links import link_saz_teacher

pytestmark = [pytest.mark.django_db, pytest.mark.req("FR-001", "FR-004", "FR-016", "SEC-002")]
HTML = (Path(__file__).parent.parent / "fixtures" / "saz" / "schedule_preview.html").read_text(encoding="utf-8")


def run_import():
    return import_schedule(parse_schedule(HTML), date(2026, 9, 1))


@pytest.fixture
def source(db):
    Room.objects.create(building="1", number="223", capacity=60)
    Room.objects.create(building="1", number="225", capacity=30)
    run_import()
    return User.objects.get(full_name="А.А. Альфа")


@pytest.fixture
def real_teacher(teacher):
    teacher.external_identity_id = "confirmed-microsoft-oid"
    teacher.save(update_fields=["external_identity_id"])
    return teacher


def test_link_moves_lessons_and_existing_notifications(source, real_teacher, dispatcher):
    lesson_ids = set(Lesson.objects.filter(teacher=source).values_list("id", flat=True))
    note_ids = set(Notification.objects.filter(user=source).values_list("id", flat=True))
    assert lesson_ids and note_ids
    link = link_saz_teacher(source, real_teacher, dispatcher)
    assert link.created_by == dispatcher
    assert set(Lesson.objects.filter(teacher=real_teacher).values_list("id", flat=True)) == lesson_ids
    assert set(Notification.objects.filter(user=real_teacher).values_list("id", flat=True)) == note_ids
    source.refresh_from_db()
    assert not source.is_active
    assert not source.has_usable_password()


def test_reimport_keeps_link_and_existing_bookings(source, real_teacher, dispatcher):
    link_saz_teacher(source, real_teacher, dispatcher)
    lesson_ids = set(Lesson.objects.values_list("id", flat=True))
    booking_rows = list(Booking.objects.order_by("id").values_list("id", "room_id", "status", "user_id"))
    result = run_import()
    assert result.teachers_created == 0
    assert result.lessons_created == 0
    assert set(Lesson.objects.values_list("id", flat=True)) == lesson_ids
    assert list(Booking.objects.order_by("id").values_list("id", "room_id", "status", "user_id")) == booking_rows
    assert not Lesson.objects.filter(teacher=source).exists()
    assert Lesson.objects.filter(teacher=real_teacher).exists()


def test_verified_microsoft_login_returns_canonical_teacher(source, real_teacher, dispatcher, settings):
    settings.MS_TENANT_ID = "university-tenant"
    link_saz_teacher(source, real_teacher, dispatcher)
    user = user_from_claims(
        {
            "tid": "university-tenant",
            "oid": real_teacher.external_identity_id,
            "email": real_teacher.email,
            "name": "Ім'я Microsoft",
        }
    )
    assert user == real_teacher
    assert user.role == User.RoleChoices.TEACHER
    assert user.lessons_taught.exists()


def test_schedule_shows_linked_lessons_only_to_owner(source, real_teacher, dispatcher, other_teacher, api_client):
    expected = {str(pk) for pk in Lesson.objects.filter(teacher=source).values_list("id", flat=True)}
    link_saz_teacher(source, real_teacher, dispatcher)
    api_client.force_authenticate(real_teacher)
    response = api_client.get(reverse("schedule"))
    assert response.status_code == 200
    assert {str(item["lesson_id"]) for item in response.json()} == expected
    api_client.force_authenticate(other_teacher)
    response = api_client.get(reverse("schedule"))
    assert response.status_code == 200
    assert response.json() == []


def test_conflict_notifications_use_canonical_teacher(source, real_teacher, dispatcher, api_client):
    # Імітація нового імпорту після зіставлення без старих сповіщень.
    link_saz_teacher(source, real_teacher, dispatcher)
    from api.services.conflicts import notify_teachers
    from api.models import Conflict

    conflict = Conflict.objects.filter(first_lesson__teacher=real_teacher).first()
    if conflict is None:
        conflict = Conflict.objects.filter(second_lesson__teacher=real_teacher).first()
    assert conflict is not None
    before = Notification.objects.filter(user=real_teacher, type="conflict_detected").count()
    notify_teachers(conflict)
    assert Notification.objects.filter(user=real_teacher, type="conflict_detected").count() == before + 1
    assert not Notification.objects.filter(user=source).exists()
    api_client.force_authenticate(real_teacher)
    response = api_client.get(reverse("notification-list"))
    assert response.status_code == 200
    assert response.json()["notifications"]


def test_repeated_link_is_idempotent(source, real_teacher, dispatcher):
    first = link_saz_teacher(source, real_teacher, dispatcher)
    second = link_saz_teacher(source, real_teacher, dispatcher)
    assert first.pk == second.pk
    assert SazTeacherLink.objects.count() == 1


def test_linked_teacher_can_change_room_and_reimport_keeps_it(
    source, real_teacher, dispatcher, other_teacher, other_room, api_client
):
    booking = Booking.objects.filter(lesson__teacher=source).first()
    link_saz_teacher(source, real_teacher, dispatcher)
    url = reverse("booking-change-room", args=[booking.pk])
    api_client.force_authenticate(other_teacher)
    assert api_client.post(url, {"room_id": str(other_room.pk)}, format="json").status_code == 403
    api_client.force_authenticate(real_teacher)
    response = api_client.post(url, {"room_id": str(other_room.pk), "reason": "Перевірка зіставлення"}, format="json")
    assert response.status_code == 200
    run_import()
    booking.refresh_from_db()
    assert booking.room == other_room
    assert booking.lesson.teacher == real_teacher


def test_link_to_another_account_is_rejected(source, real_teacher, dispatcher, other_teacher):
    link_saz_teacher(source, real_teacher, dispatcher)
    other_teacher.external_identity_id = "other-oid"
    other_teacher.save(update_fields=["external_identity_id"])
    with pytest.raises(ValidationError):
        link_saz_teacher(source, other_teacher, dispatcher)
    assert SazTeacherLink.objects.get(placeholder=source).teacher == real_teacher


@pytest.mark.parametrize("role", ["student", "teacher"])
def test_regular_user_cannot_link(source, real_teacher, role):
    actor = User.objects.create(email=f"actor-{role}@ukma.edu.ua", role=role)
    with pytest.raises(PermissionDenied):
        link_saz_teacher(source, real_teacher, actor)
    assert not SazTeacherLink.objects.exists()


@pytest.mark.parametrize(
    "change",
    [
        {"role": "student"},
        {"is_active": False},
        {"external_identity_id": None},
        {"external_identity_id": ""},
        {"email": "target@saz.invalid"},
    ],
)
def test_invalid_target_is_rejected(source, real_teacher, dispatcher, change):
    for field, value in change.items():
        setattr(real_teacher, field, value)
    real_teacher.save(update_fields=list(change))
    with pytest.raises(ValidationError):
        link_saz_teacher(source, real_teacher, dispatcher)
    assert not SazTeacherLink.objects.exists()
    assert Lesson.objects.filter(teacher=source).exists()


def test_real_account_cannot_be_used_as_source(real_teacher, other_teacher, dispatcher):
    with pytest.raises(ValidationError):
        link_saz_teacher(real_teacher, other_teacher, dispatcher)


def test_failure_rolls_back_link_and_lesson_transfer(source, real_teacher, dispatcher):
    original_update = QuerySet.update

    def failing_update(queryset, **kwargs):
        if queryset.model is Notification:
            raise RuntimeError("simulated notification storage failure")
        return original_update(queryset, **kwargs)

    with patch.object(QuerySet, "update", failing_update), pytest.raises(RuntimeError):
        link_saz_teacher(source, real_teacher, dispatcher)
    assert not SazTeacherLink.objects.exists()
    assert Lesson.objects.filter(teacher=source).exists()
    assert not Lesson.objects.filter(teacher=real_teacher).exists()
    source.refresh_from_db()
    assert source.is_active


def test_link_does_not_rewrite_audit_history(source, real_teacher, dispatcher):
    booking = Booking.objects.filter(lesson__teacher=source).first()
    record = AuditLog.objects.create(booking=booking, user=dispatcher, action="room_changed", reason="Історична дія")
    link_saz_teacher(source, real_teacher, dispatcher)
    record.refresh_from_db()
    assert record.user == dispatcher
    assert record.reason == "Історична дія"


def grant_admin_access(user):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    user.user_permissions.add(
        *Permission.objects.filter(
            content_type__app_label="api",
            codename__in=[
                "add_sazteacherlink",
                "view_sazteacherlink",
            ],
        )
    )


def test_dispatcher_can_create_link_in_admin(source, real_teacher, dispatcher, client):
    grant_admin_access(dispatcher)
    client.force_login(dispatcher)
    response = client.post(
        reverse("admin:api_sazteacherlink_add"),
        {
            "placeholder": str(source.pk),
            "teacher": str(real_teacher.pk),
            "_save": "Зберегти",
        },
    )
    assert response.status_code == 302
    assert SazTeacherLink.objects.get(placeholder=source).teacher == real_teacher


def test_staff_teacher_cannot_add_link_even_with_model_permission(source, real_teacher, client):
    grant_admin_access(real_teacher)
    client.force_login(real_teacher)
    response = client.post(
        reverse("admin:api_sazteacherlink_add"),
        {
            "placeholder": str(source.pk),
            "teacher": str(real_teacher.pk),
        },
    )
    assert response.status_code == 403
    assert not SazTeacherLink.objects.exists()


def test_admin_rejects_invalid_target_with_form_error(source, student, dispatcher, client):
    grant_admin_access(dispatcher)
    client.force_login(dispatcher)
    response = client.post(
        reverse("admin:api_sazteacherlink_add"),
        {
            "placeholder": str(source.pk),
            "teacher": str(student.pk),
            "_save": "Зберегти",
        },
    )
    assert response.status_code == 200
    assert response.context["adminform"].form.errors
    assert not SazTeacherLink.objects.exists()


def test_deactivated_target_causes_atomic_import_failure(source, real_teacher, dispatcher):
    link_saz_teacher(source, real_teacher, dispatcher)
    real_teacher.is_active = False
    real_teacher.save(update_fields=["is_active"])
    before = set(Lesson.objects.values_list("id", "teacher_id"))
    with pytest.raises(ValueError, match="неактивний"):
        run_import()
    assert set(Lesson.objects.values_list("id", "teacher_id")) == before
