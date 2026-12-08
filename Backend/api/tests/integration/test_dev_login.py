"""
Інтеграційні тести для dev_login (api/auth_views.py).

Примітка щодо використання ШІ: тести підготовлено за допомогою ШІ-асистента;
локальний запуск і перевірку покриття виконує Мельник Дар'я.
"""

import pytest
from django.contrib.auth import get_user_model

from api.tests.conftest import at

User = get_user_model()

pytestmark = [pytest.mark.django_db, pytest.mark.req("SEC-001")]

DEV_LOGIN_URL = "/auth/dev-login/"


def test_dev_login_returns_403_when_disabled(client, settings):
    settings.ALLOW_DEV_LOGIN = False

    response = client.get(DEV_LOGIN_URL)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_dev_login_returns_400_for_invalid_role(client, settings):
    settings.ALLOW_DEV_LOGIN = True

    response = client.get(DEV_LOGIN_URL, {"role": "superuser"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_ROLE"


def test_dev_login_teacher_logs_in_existing_teacher_with_lessons(client, settings, teacher, make_lesson):
    settings.ALLOW_DEV_LOGIN = True
    make_lesson(at(10), at(11, 30), lesson_teacher=teacher)

    response = client.get(DEV_LOGIN_URL, {"role": User.RoleChoices.TEACHER})

    assert response.status_code == 302
    assert response["Location"] == settings.LOGIN_REDIRECT_URL
    assert client.session["_auth_user_id"] == str(teacher.pk)


def test_dev_login_creates_demo_teacher_when_no_teacher_has_lessons(client, settings):
    settings.ALLOW_DEV_LOGIN = True

    response = client.get(DEV_LOGIN_URL, {"role": User.RoleChoices.TEACHER})

    assert response.status_code == 302
    assert response["Location"] == settings.LOGIN_REDIRECT_URL
    demo_teacher = User.objects.get(email="demo_teacher@ukma.edu.ua")
    assert demo_teacher.role == User.RoleChoices.TEACHER
    assert client.session["_auth_user_id"] == str(demo_teacher.pk)


def test_dev_login_updates_existing_demo_user_role_if_changed(client, settings):
    settings.ALLOW_DEV_LOGIN = True
    demo_user = User.objects.create(
        email="demo_dispatcher@ukma.edu.ua",
        full_name="Демо Dispatcher",
        role=User.RoleChoices.STUDENT,
        external_identity_id="dev-mock-id-dispatcher",
    )

    response = client.get(DEV_LOGIN_URL, {"role": User.RoleChoices.DISPATCHER})

    assert response.status_code == 302
    demo_user.refresh_from_db()
    assert demo_user.role == User.RoleChoices.DISPATCHER
    assert client.session["_auth_user_id"] == str(demo_user.pk)


def test_dev_login_student_assigns_group_from_first_lesson(client, settings, make_lesson):
    settings.ALLOW_DEV_LOGIN = True
    lesson = make_lesson(at(10), at(11, 30))

    response = client.get(DEV_LOGIN_URL)

    assert response.status_code == 302
    assert response["Location"] == settings.LOGIN_REDIRECT_URL
    demo_student = User.objects.get(email="demo_student@ukma.edu.ua")
    assert demo_student.role == User.RoleChoices.STUDENT
    assert demo_student.group == lesson.group


def test_dev_login_student_without_lessons_keeps_group_none(client, settings):
    settings.ALLOW_DEV_LOGIN = True

    response = client.get(DEV_LOGIN_URL, {"role": User.RoleChoices.STUDENT})

    assert response.status_code == 302
    demo_student = User.objects.get(email="demo_student@ukma.edu.ua")
    assert demo_student.group is None
