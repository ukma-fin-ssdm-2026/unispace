"""
Тести керування користувачами та ролями диспетчером (FR-003, FR-002):
GET /api/v1/users/ і PATCH /api/v1/users/{id}/.

Перевіряємо: перелік із фільтрами й пагінацією, зміну ролі, відмову студенту й викладачу (вони не можуть
змінювати ролі, зокрема власну), валідацію, заборону змінювати власну роль і те, що нова роль діє
з наступного запиту. Тести працюють зі справжньою базою PostgreSQL.

Примітка щодо використання ШІ: тести й ендпоінт написано з допомогою ШІ (Claude) за FR-003 і критеріями
прийняття з requirements.md. Код верифікувала Тимохина Ксенія.
"""

from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from api.models import User

pytestmark = [pytest.mark.django_db, pytest.mark.req("FR-003")]

# ==========================================
# Хелпери
# ==========================================


def list_users(client, **params):
    return client.get(reverse("user-list"), params)


def set_role(client, user, role=None, **extra):
    body = dict(extra)
    if role is not None:
        body["role"] = role
    return client.patch(reverse("user-role", args=[user.id]), body, format="json")


def make_user(email, role="student", full_name=""):
    return User.objects.create(email=email, full_name=full_name, role=role)


def role_in_db(user):
    return User.objects.get(pk=user.pk).role


@pytest.fixture
def dispatcher_client(api_client, dispatcher):
    api_client.force_authenticate(user=dispatcher)
    return api_client


# ==========================================
# Перелік користувачів: доступ
# ==========================================


def test_anonymous_cannot_list_users(api_client):
    assert list_users(api_client).status_code == status.HTTP_403_FORBIDDEN


def test_student_cannot_list_users(api_client, student):
    api_client.force_authenticate(user=student)

    assert list_users(api_client).status_code == status.HTTP_403_FORBIDDEN


def test_teacher_cannot_list_users(api_client, teacher):
    api_client.force_authenticate(user=teacher)

    assert list_users(api_client).status_code == status.HTTP_403_FORBIDDEN


# ==========================================
# Перелік користувачів: вміст, фільтри, пагінація
# ==========================================


def test_dispatcher_sees_users_with_roles_sorted_by_email(dispatcher_client, dispatcher, teacher, student, group):
    response = list_users(dispatcher_client)

    assert response.status_code == status.HTTP_200_OK
    emails = [item["email"] for item in response.data]
    assert emails == sorted(emails)
    by_email = {item["email"]: item for item in response.data}
    assert by_email[student.email]["role"] == "student"
    assert str(by_email[student.email]["group"]) == str(group.id)
    assert by_email[teacher.email]["role"] == "teacher"
    assert by_email[dispatcher.email]["role"] == "dispatcher"
    assert set(by_email[student.email]) == {"id", "email", "full_name", "role", "group", "is_active"}


def test_list_does_not_expose_secrets(dispatcher_client, student):
    User.objects.filter(pk=student.pk).update(external_identity_id="ms-secret-id")

    item = next(i for i in list_users(dispatcher_client).data if i["email"] == student.email)

    assert "external_identity_id" not in item
    assert "password" not in item


def test_filter_by_role(dispatcher_client, dispatcher, teacher, student, other_teacher):
    response = list_users(dispatcher_client, role="teacher")

    assert response.status_code == status.HTTP_200_OK
    assert {item["email"] for item in response.data} == {teacher.email, other_teacher.email}


def test_filter_by_unknown_role_returns_400(dispatcher_client):
    response = list_users(dispatcher_client, role="admin")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["code"] == "VALIDATION_ERROR"
    assert response.data["error"]["details"][0]["field"] == "role"


def test_search_matches_email_and_full_name_case_insensitively(dispatcher_client):
    make_user("ivanenko@ukma.edu.ua", full_name="Петро Іваненко")
    make_user("other@ukma.edu.ua", full_name="ІВАН Коваль")
    make_user("nobody@ukma.edu.ua", full_name="Марія Шевчук")

    by_name = list_users(dispatcher_client, search="іван")
    by_email = list_users(dispatcher_client, search="NOBODY@")

    assert {item["email"] for item in by_name.data} == {"ivanenko@ukma.edu.ua", "other@ukma.edu.ua"}
    assert [item["email"] for item in by_email.data] == ["nobody@ukma.edu.ua"]


def test_search_and_role_filters_combine(dispatcher_client):
    make_user("anna.s@ukma.edu.ua", role="student")
    make_user("anna.t@ukma.edu.ua", role="teacher")

    response = list_users(dispatcher_client, search="anna", role="teacher")

    assert [item["email"] for item in response.data] == ["anna.t@ukma.edu.ua"]


def test_search_without_matches_returns_empty_list(dispatcher_client):
    response = list_users(dispatcher_client, search="немає-такого")

    assert response.status_code == status.HTTP_200_OK
    assert response.data == []


def test_blank_search_does_not_filter(dispatcher_client, student):
    response = list_users(dispatcher_client, search="   ")

    assert response.status_code == status.HTTP_200_OK
    assert student.email in {item["email"] for item in response.data}


def test_limit_and_offset_page_through_users(dispatcher_client):
    for n in range(5):
        make_user(f"page{n}@ukma.edu.ua")

    first = list_users(dispatcher_client, search="page", limit=2)
    second = list_users(dispatcher_client, search="page", limit=2, offset=2)
    last = list_users(dispatcher_client, search="page", limit=2, offset=4)

    assert [i["email"] for i in first.data] == ["page0@ukma.edu.ua", "page1@ukma.edu.ua"]
    assert [i["email"] for i in second.data] == ["page2@ukma.edu.ua", "page3@ukma.edu.ua"]
    assert [i["email"] for i in last.data] == ["page4@ukma.edu.ua"]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"limit": "abc"}])
def test_invalid_pagination_returns_400(dispatcher_client, params):
    assert list_users(dispatcher_client, **params).status_code == status.HTTP_400_BAD_REQUEST


def test_limit_boundaries_are_accepted(dispatcher_client):
    assert list_users(dispatcher_client, limit=1).status_code == status.HTTP_200_OK
    assert list_users(dispatcher_client, limit=200).status_code == status.HTTP_200_OK


# ==========================================
# Зміна ролі: успішні сценарії
# ==========================================


@pytest.mark.parametrize("new_role", ["student", "teacher", "dispatcher"])
def test_dispatcher_assigns_any_supported_role(dispatcher_client, new_role):
    current = "teacher" if new_role != "teacher" else "student"
    target = make_user("target@ukma.edu.ua", role=current)

    response = set_role(dispatcher_client, target, new_role)

    assert response.status_code == status.HTTP_200_OK
    assert str(response.data["id"]) == str(target.id)
    assert response.data["role"] == new_role
    assert role_in_db(target) == new_role


def test_changing_role_keeps_other_account_fields(dispatcher_client, student, group):
    set_role(dispatcher_client, student, "teacher")

    student.refresh_from_db()
    assert student.email == "student@ukma.edu.ua"
    assert student.full_name == "Тестовий Студент"
    assert student.group == group


def test_extra_fields_in_body_are_ignored(dispatcher_client, student):
    response = set_role(dispatcher_client, student, "teacher", email="hacked@ukma.edu.ua", is_active=False)

    assert response.status_code == status.HTTP_200_OK
    student.refresh_from_db()
    assert student.email == "student@ukma.edu.ua"
    assert student.is_active is True


def test_assigning_current_role_is_a_noop(dispatcher_client, teacher):
    response = set_role(dispatcher_client, teacher, "teacher")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["role"] == "teacher"


def test_dispatcher_may_confirm_own_current_role(dispatcher_client, dispatcher):
    response = set_role(dispatcher_client, dispatcher, "dispatcher")

    assert response.status_code == status.HTTP_200_OK
    assert role_in_db(dispatcher) == "dispatcher"


# ==========================================
# Зміна ролі: доступ (студент і викладач не змінюють ролі)
# ==========================================


def test_anonymous_cannot_change_role(api_client, student):
    response = set_role(api_client, student, "dispatcher")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert role_in_db(student) == "student"


def test_student_cannot_change_other_users_role(api_client, student, teacher):
    api_client.force_authenticate(user=student)

    response = set_role(api_client, teacher, "student")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert role_in_db(teacher) == "teacher"


def test_student_cannot_promote_themselves(api_client, student):
    api_client.force_authenticate(user=student)

    response = set_role(api_client, student, "dispatcher")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert role_in_db(student) == "student"


def test_teacher_cannot_change_roles(api_client, teacher, student):
    api_client.force_authenticate(user=teacher)

    assert set_role(api_client, student, "teacher").status_code == status.HTTP_403_FORBIDDEN
    assert set_role(api_client, teacher, "dispatcher").status_code == status.HTTP_403_FORBIDDEN
    assert role_in_db(student) == "student"
    assert role_in_db(teacher) == "teacher"


# ==========================================
# Зміна ролі: помилки
# ==========================================


def test_unknown_user_returns_404(dispatcher_client):
    response = dispatcher_client.patch(reverse("user-role", args=[uuid4()]), {"role": "teacher"}, format="json")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("bad_role", ["admin", "", "Teacher", None])
def test_invalid_role_returns_400_and_changes_nothing(dispatcher_client, student, bad_role):
    response = dispatcher_client.patch(reverse("user-role", args=[student.id]), {"role": bad_role}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error"]["details"][0]["field"] == "role"
    assert role_in_db(student) == "student"


def test_missing_role_returns_400(dispatcher_client, student):
    response = set_role(dispatcher_client, student)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert role_in_db(student) == "student"


def test_dispatcher_cannot_change_own_role(dispatcher_client, dispatcher):
    response = set_role(dispatcher_client, dispatcher, "student")

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["error"]["code"] == "CONFLICT"
    assert role_in_db(dispatcher) == "dispatcher"


def test_dispatcher_can_demote_another_dispatcher(dispatcher_client):
    colleague = make_user("colleague@ukma.edu.ua", role="dispatcher")

    response = set_role(dispatcher_client, colleague, "teacher")

    assert response.status_code == status.HTTP_200_OK
    assert role_in_db(colleague) == "teacher"


# ==========================================
# Нова роль визначає доступ (FR-002, критерій FR-003)
# ==========================================


def session_client(user):
    """Клієнт із сесією: користувача під час кожного запиту читають із бази, як у справжньому вході."""
    client = APIClient()
    client.force_login(user)
    return client


def test_promoted_user_gets_dispatcher_access_immediately(dispatcher_client, student):
    user_client = session_client(student)
    assert user_client.get(reverse("audit-log-list")).status_code == status.HTTP_403_FORBIDDEN

    assert set_role(dispatcher_client, student, "dispatcher").status_code == status.HTTP_200_OK

    assert user_client.get(reverse("audit-log-list")).status_code == status.HTTP_200_OK


def test_demoted_dispatcher_loses_dispatcher_access_immediately(dispatcher_client):
    colleague = make_user("colleague@ukma.edu.ua", role="dispatcher")
    colleague_client = session_client(colleague)
    assert colleague_client.get(reverse("audit-log-list")).status_code == status.HTTP_200_OK

    assert set_role(dispatcher_client, colleague, "student").status_code == status.HTTP_200_OK

    assert colleague_client.get(reverse("audit-log-list")).status_code == status.HTTP_403_FORBIDDEN
    assert colleague_client.get(reverse("user-list")).status_code == status.HTTP_403_FORBIDDEN


def test_promoted_student_can_now_manage_roles(dispatcher_client, student, teacher):
    set_role(dispatcher_client, student, "dispatcher")

    response = set_role(session_client(student), teacher, "student")

    assert response.status_code == status.HTTP_200_OK
    assert role_in_db(teacher) == "student"
