"""
Тести бізнес-правила SEC-003: аудит-лог бронювань є append-only.

Модуль: api.models.AuditLog і AppendOnlyQuerySet, а також тригер PostgreSQL api_auditlog_append_only
(міграція 0005), який захищає журнал в обхід ORM і гарантує зберігання записів, старших за 12 місяців.
Кожен тест має структуру AAA (Arrange / Act / Assert), а назва тесту - речення про очікувану поведінку.

Примітка щодо використання ШІ: тести написано з допомогою ШІ (Claude) за кодом
api/models.py і вимогою SEC-003; перевірено запуском pytest і звітом покриття.
"""

import uuid
from datetime import timedelta
from unittest.mock import Mock, patch

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, models, transaction
from django.utils import timezone

from api.models import AuditLog
from api.tests.conftest import at

pytestmark = pytest.mark.req("US-04", "SEC-003")

# ==========================================
# Успішне створення (Append)
# ==========================================


@pytest.mark.django_db
def test_new_audit_record_with_all_fields_is_saved(make_booking, teacher, room, other_room):
    # Arrange
    booking = make_booking(at(10), at(11, 30))

    # Act
    record = AuditLog.objects.create(
        booking=booking,
        user=teacher,
        action="room_changed",
        previous_room=room,
        new_room=other_room,
        reason="Зламався проєктор",
    )

    # Assert
    saved = AuditLog.objects.get(pk=record.pk)
    assert saved.previous_room == room
    assert saved.new_room == other_room
    assert saved.created_at is not None


@pytest.mark.django_db
def test_audit_record_with_only_required_fields_is_saved(make_booking, teacher):
    # Arrange: граничний випадок - усі необовʼязкові поля порожні (скасування без зміни аудиторії)
    booking = make_booking(at(12), at(13, 30))

    # Act
    record = AuditLog.objects.create(booking=booking, user=teacher, action="booking_cancelled")

    # Assert
    saved = AuditLog.objects.get(pk=record.pk)
    assert saved.previous_room is None
    assert saved.new_room is None
    assert saved.reason == ""

    # ==========================================
    # Заборона змін та видалення (Окремі записи)
    # ==========================================


@pytest.mark.django_db
def test_changing_saved_audit_record_is_forbidden_and_keeps_original_data(audit_log):
    # Arrange
    audit_log.reason = "Підроблена причина"

    # Act
    with pytest.raises(ValidationError, match="не можна змінювати"):
        audit_log.save()

    # Assert
    audit_log.refresh_from_db()
    assert audit_log.reason == "Зламався проєктор"


@pytest.mark.django_db
def test_deleting_audit_record_is_forbidden_and_keeps_record(audit_log):
    # Arrange
    record_id = audit_log.pk

    # Act
    with pytest.raises(ValidationError, match="не можна видаляти"):
        audit_log.delete()

    # Assert
    assert AuditLog.objects.filter(pk=record_id).exists()

    # ==========================================
    # Заборона масових операцій (QuerySet)
    # ==========================================


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("operation", "kwargs", "message"),
    [
        ("update", {"reason": "Масова зміна"}, "не можна змінювати"),
        ("delete", {}, "не можна видаляти"),
    ],
    ids=["bulk-update", "bulk-delete"],
)
def test_bulk_operation_on_audit_log_is_forbidden(audit_log, operation, kwargs, message):
    # Arrange
    queryset = AuditLog.objects.all()

    # Act
    with pytest.raises(ValidationError, match=message):
        getattr(queryset, operation)(**kwargs)

    # Assert
    audit_log.refresh_from_db()
    assert AuditLog.objects.count() == 1
    assert audit_log.reason == "Зламався проєктор"

    # ==========================================
    # Захист на рівні PostgreSQL (обхід ORM)
    # ==========================================


def run_raw_sql(sql, params):
    """Виконує SQL напряму, оминаючи ORM; savepoint дає змогу працювати з базою після відхиленого запиту."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql, params)


@pytest.mark.django_db
def test_raw_sql_update_of_audit_record_is_rejected_by_postgresql(audit_log):
    # Arrange: SQL у літералі (без форматування), таблиця - api_auditlog
    sql = "UPDATE api_auditlog SET reason = %s WHERE id = %s"

    # Act
    with pytest.raises(DatabaseError, match="SEC-003"):
        run_raw_sql(sql, ["Підроблена причина", audit_log.pk])

    # Assert
    audit_log.refresh_from_db()
    assert audit_log.reason == "Зламався проєктор"


@pytest.mark.django_db
def test_raw_sql_delete_of_audit_record_is_rejected_by_postgresql(audit_log):
    # Arrange
    sql = "DELETE FROM api_auditlog WHERE id = %s"

    # Act
    with pytest.raises(DatabaseError, match="SEC-003"):
        run_raw_sql(sql, [audit_log.pk])

    # Assert
    assert AuditLog.objects.filter(pk=audit_log.pk).exists()


@pytest.mark.django_db
def test_raw_delete_bypassing_orm_checks_is_rejected_by_postgresql(audit_log):
    # Arrange: _raw_delete оминає AppendOnlyQuerySet.delete() і сигнали Django
    queryset = AuditLog.objects.filter(pk=audit_log.pk)

    # Act
    with pytest.raises(DatabaseError, match="SEC-003"):
        with transaction.atomic():
            queryset._raw_delete(using=queryset.db)

    # Assert
    assert AuditLog.objects.count() == 1


@pytest.mark.django_db
def test_audit_record_older_than_twelve_months_is_kept_and_cannot_be_deleted(make_booking, teacher):
    # Arrange: запис 13-місячної давнини. Дату створення не можна змінити, тож запис вставляємо одразу зі старою
    # датою (вставка дозволена, append-only забороняє лише зміну й видалення)
    booking = make_booking(at(10), at(11, 30))
    record_id = uuid.uuid4()
    thirteen_months_ago = timezone.now() - timedelta(days=396)
    run_raw_sql(
        "INSERT INTO api_auditlog (id, booking_id, user_id, action, reason, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        [record_id, booking.pk, teacher.pk, "room_changed", "Старий запис", thirteen_months_ago],
    )
    record = AuditLog.objects.get(pk=record_id)

    # Act: спроби прибрати старі записи через ORM і напряму SQL, як зробило б «очищення» журналу
    with pytest.raises(ValidationError, match="не можна видаляти"):
        record.delete()
    with pytest.raises(DatabaseError, match="SEC-003"):
        run_raw_sql("DELETE FROM api_auditlog WHERE created_at < %s", [timezone.now() - timedelta(days=365)])

    # Assert: запис старший за 12 місяців зберігається (SEC-003)
    assert AuditLog.objects.filter(pk=record_id, reason="Старий запис").exists()

    # ==========================================
    # Ізольовані перевірки (Mocks)
    # ==========================================


def test_saving_existing_audit_record_is_rejected_before_reaching_database():
    # Arrange: дублер (mock) замість стану запису і замість збереження в базу - тест працює без БД
    record = AuditLog(action="room_changed")
    record._state = Mock(adding=False)

    # Act
    with patch.object(models.Model, "save") as database_save:
        with pytest.raises(ValidationError, match="не можна змінювати"):
            record.save()

    # Assert
    database_save.assert_not_called()
