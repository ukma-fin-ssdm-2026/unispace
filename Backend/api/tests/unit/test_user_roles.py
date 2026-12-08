"""
Модульні тести сервісу зміни ролі (FR-003): api/services/users.py.

Примітка щодо використання ШІ: тести написано з допомогою ШІ (Claude) за FR-003. Код верифікувала Тимохина Ксенія.
"""

import logging

import pytest

from api.models import User
from api.services.users import SelfRoleChangeError, change_user_role

pytestmark = [pytest.mark.django_db, pytest.mark.req("FR-003")]


def test_changes_role_and_persists_it(dispatcher, student):
    changed = change_user_role(dispatcher, student, "teacher")

    assert changed is True
    assert User.objects.get(pk=student.pk).role == "teacher"


def test_same_role_is_noop(dispatcher, teacher, caplog):
    with caplog.at_level(logging.INFO, logger="api.services.users"):
        changed = change_user_role(dispatcher, teacher, "teacher")

    assert changed is False
    assert caplog.records == []


def test_self_change_is_rejected_and_keeps_role(dispatcher):
    with pytest.raises(SelfRoleChangeError):
        change_user_role(dispatcher, dispatcher, "student")

    assert User.objects.get(pk=dispatcher.pk).role == "dispatcher"


def test_self_assignment_of_current_role_is_allowed(dispatcher):
    assert change_user_role(dispatcher, dispatcher, "dispatcher") is False


def test_change_is_logged_with_actor_and_roles(dispatcher, student, caplog):
    with caplog.at_level(logging.INFO, logger="api.services.users"):
        change_user_role(dispatcher, student, "teacher")

    message = caplog.records[0].getMessage()
    assert str(student.id) in message and str(dispatcher.id) in message
    assert "student -> teacher" in message


def test_only_role_column_is_written(dispatcher, student):
    stale = User.objects.get(pk=student.pk)
    User.objects.filter(pk=student.pk).update(full_name="Нове ім'я")

    change_user_role(dispatcher, stale, "teacher")

    fresh = User.objects.get(pk=student.pk)
    assert fresh.role == "teacher"
    assert fresh.full_name == "Нове ім'я"
