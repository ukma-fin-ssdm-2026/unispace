"""
Інтеграційні тести API обраних дисциплін студента (StudentDiscipline).

Примітка щодо використання ШІ: тести підготовлено за допомогою ШІ-асистента;
локальний запуск і перевірку покриття виконує Мельник Дар'я.
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework import status

from api.models import AcademicGroup, StudentDiscipline, User
from api.tests.conftest import at

pytestmark = [pytest.mark.django_db, pytest.mark.req("US-05", "SEC-001")]


def create_lesson_with_subject(make_lesson, start, end, subject, lesson_group):
    lesson = make_lesson(start, end, lesson_group=lesson_group)
    lesson.subject = subject
    lesson.save(update_fields=["subject"])
    return lesson


# ==========================================
# Права доступу (IsStudent)
# ==========================================


@pytest.mark.parametrize("role", [None, User.RoleChoices.TEACHER, User.RoleChoices.DISPATCHER])
def test_non_student_cannot_access_discipline_endpoints(api_client, role):
    if role is not None:
        non_student = User.objects.create(email=f"non-student-{role}@ukma.edu.ua", role=role)
        api_client.force_authenticate(user=non_student)

    random_id = uuid.uuid4()
    assert api_client.get(reverse("available-disciplines")).status_code == status.HTTP_403_FORBIDDEN
    assert api_client.get(reverse("my-disciplines-list")).status_code == status.HTTP_403_FORBIDDEN
    assert api_client.post(reverse("my-disciplines-list"), {}, format="json").status_code == status.HTTP_403_FORBIDDEN
    assert (
        api_client.patch(reverse("my-disciplines-detail", args=[random_id]), {}, format="json").status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        api_client.delete(reverse("my-disciplines-detail", args=[random_id])).status_code == status.HTTP_403_FORBIDDEN
    )


# ==========================================
# Пошук доступних дисциплін (GET /api/v1/disciplines/available/)
# ==========================================


def test_available_disciplines_normalizes_subjects_and_prefers_practice_groups(api_client, student, make_lesson):
    practice_group = AcademicGroup.objects.create(name="КН, 3 р.н., група 1", source_key="cs-3-g1")
    lecture_stream = AcademicGroup.objects.create(name="КН, 3 р.н., лекційний потік", source_key="cs-3-stream")

    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми (лекція)", lecture_stream)
    create_lesson_with_subject(make_lesson, at(10, 30), at(12), "Алгоритми (практика)", practice_group)
    create_lesson_with_subject(make_lesson, at(12, 30), at(14), "Філософія", lecture_stream)
    create_lesson_with_subject(make_lesson, at(14, 30), at(16), "   ", practice_group)

    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("available-disciplines"))

    assert response.status_code == status.HTTP_200_OK
    by_subject = {item["subject"]: item["groups"] for item in response.json()}
    assert set(by_subject) == {"Алгоритми", "Філософія"}
    assert [group["name"] for group in by_subject["Алгоритми"]] == ["КН, 3 р.н., група 1"]
    assert [group["name"] for group in by_subject["Філософія"]] == ["КН, 3 р.н., лекційний потік"]


def test_available_disciplines_filters_by_query(api_client, student, make_lesson):
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Бази даних (практика)", student.group)
    create_lesson_with_subject(make_lesson, at(10, 30), at(12), "Філософія", student.group)

    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("available-disciplines"), {"q": "бази"})

    assert response.status_code == status.HTTP_200_OK
    assert [item["subject"] for item in response.json()] == ["Бази даних"]


# ==========================================
# Список і автозаповнення дисциплін (GET /api/v1/my-disciplines/)
# ==========================================


def test_my_disciplines_seeds_mandatory_subjects_and_filters_available_groups(api_client, student, make_lesson):
    own_group = AcademicGroup.objects.create(name="КН, 3 р.н., група 1", source_key="cs-3-g1")
    parallel_group = AcademicGroup.objects.create(name="КН, 3 р.н., група 2", source_key="cs-3-g2")
    lecture_stream = AcademicGroup.objects.create(name="КН, 3 р.н., лекційний потік", source_key="cs-3-stream")
    other_specialty_group = AcademicGroup.objects.create(name="ІПЗ, 3 р.н., група 1", source_key="se-3-g1")

    student.group = own_group
    student.save(update_fields=["group"])

    # Предмет є у власній групі та в іншій спеціальності -> має обрати власну групу
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми (практика)", own_group)
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми (практика)", parallel_group)
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми (практика)", other_specialty_group)

    # Предмет є на лекційному потоці й у паралельній групі -> має обрати практичну групу замість потоку
    create_lesson_with_subject(make_lesson, at(10, 30), at(12), "Бази даних (лекція)", lecture_stream)
    create_lesson_with_subject(make_lesson, at(12, 30), at(14), "Бази даних (практика)", parallel_group)

    # Порожня назва предмета ігнорується
    create_lesson_with_subject(make_lesson, at(14, 30), at(16), "", own_group)

    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("my-disciplines-list"))

    assert response.status_code == status.HTTP_200_OK
    by_subject = {item["subject"]: item for item in response.json()}
    assert set(by_subject) == {"Алгоритми", "Бази даних"}
    assert by_subject["Алгоритми"]["group"]["id"] == str(own_group.id)
    assert [g["name"] for g in by_subject["Алгоритми"]["available_groups"]] == [
        "КН, 3 р.н., група 1",
        "КН, 3 р.н., група 2",
    ]
    assert by_subject["Бази даних"]["group"]["id"] == str(parallel_group.id)


def test_my_disciplines_skips_seeding_for_student_without_group_or_unformatted_group(api_client, student, make_lesson):
    # Група за замовчуванням у фікстурі має назву "ІПЗ-3" (без формату "Спеціальність, X р.н.")
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми", student.group)
    api_client.force_authenticate(user=student)

    response = api_client.get(reverse("my-disciplines-list"))
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == []

    # Студент без групи
    student.group = None
    student.save(update_fields=["group"])
    response_no_group = api_client.get(reverse("my-disciplines-list"))
    assert response_no_group.status_code == status.HTTP_200_OK
    assert response_no_group.json() == []


# ==========================================
# Додавання, оновлення та видалення (POST / PATCH / DELETE)
# ==========================================


def test_student_can_add_update_and_delete_discipline(api_client, student, make_lesson):
    second_group = AcademicGroup.objects.create(name="ІПЗ-4", source_key="ipz-4")
    create_lesson_with_subject(make_lesson, at(10), at(11, 30), "Штучний інтелект (лекція)", student.group)
    api_client.force_authenticate(user=student)

    # POST: успішне створення з нормалізацією назви
    create_response = api_client.post(
        reverse("my-disciplines-list"),
        {"subject": "Штучний інтелект (практика)", "group_id": str(student.group.id)},
        format="json",
    )
    assert create_response.status_code == status.HTTP_201_CREATED
    created_data = create_response.json()
    assert created_data["subject"] == "Штучний інтелект"
    assert created_data["group"]["id"] == str(student.group.id)

    record_id = created_data["id"]

    # POST: дублікат тієї самої дисципліни -> 409
    duplicate_response = api_client.post(
        reverse("my-disciplines-list"),
        {"subject": "Штучний інтелект", "group_id": str(second_group.id)},
        format="json",
    )
    assert duplicate_response.status_code == status.HTTP_409_CONFLICT

    # PATCH: зміна групи -> 200
    patch_response = api_client.patch(
        reverse("my-disciplines-detail", args=[record_id]),
        {"group_id": str(second_group.id)},
        format="json",
    )
    assert patch_response.status_code == status.HTTP_200_OK
    assert patch_response.json()["group"]["id"] == str(second_group.id)

    # DELETE: видалення -> 204
    delete_response = api_client.delete(reverse("my-disciplines-detail", args=[record_id]))
    assert delete_response.status_code == status.HTTP_204_NO_CONTENT
    assert not StudentDiscipline.objects.filter(pk=record_id).exists()


def test_student_discipline_validation_and_not_found_errors(api_client, student):
    record = StudentDiscipline.objects.create(user=student, subject="Алгоритми", group=student.group)
    api_client.force_authenticate(user=student)

    # POST: невалідні поля -> 400
    assert (
        api_client.post(reverse("my-disciplines-list"), {"subject": ""}, format="json").status_code
        == status.HTTP_400_BAD_REQUEST
    )

    # POST: неіснуюча група -> 400
    assert (
        api_client.post(
            reverse("my-disciplines-list"),
            {"subject": "Новий предмет", "group_id": str(uuid.uuid4())},
            format="json",
        ).status_code
        == status.HTTP_400_BAD_REQUEST
    )

    # PATCH: неіснуючий запис -> 404
    assert (
        api_client.patch(
            reverse("my-disciplines-detail", args=[uuid.uuid4()]),
            {"group_id": str(student.group.id)},
            format="json",
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # PATCH: невалідний UUID групи -> 400
    assert (
        api_client.patch(
            reverse("my-disciplines-detail", args=[record.id]),
            {"group_id": "not-a-uuid"},
            format="json",
        ).status_code
        == status.HTTP_400_BAD_REQUEST
    )

    # PATCH: неіснуюча група -> 400
    assert (
        api_client.patch(
            reverse("my-disciplines-detail", args=[record.id]),
            {"group_id": str(uuid.uuid4())},
            format="json",
        ).status_code
        == status.HTTP_400_BAD_REQUEST
    )

    # DELETE: неіснуючий запис -> 404
    assert (
        api_client.delete(reverse("my-disciplines-detail", args=[uuid.uuid4()])).status_code
        == status.HTTP_404_NOT_FOUND
    )


def test_student_disciplines_edge_cases_for_full_coverage(api_client, student, make_lesson):
    # 1. Студент із відформатованою групою, але без жодного заняття для його спеціальності (1067->exit)
    empty_specialty_group = AcademicGroup.objects.create(name="ІПЗ, 2 р.н., група 1", source_key="se-2-g1")
    student.group = empty_specialty_group
    student.save(update_fields=["group"])
    api_client.force_authenticate(user=student)

    assert api_client.get(reverse("my-disciplines-list")).json() == []

    # 2. Предмет із ')' без '(' (998->1000) та лекційний потік після вже знайденої групи (1064->1055)
    lecture_stream = AcademicGroup.objects.create(name="ІПЗ, 2 р.н., лекційний потік", source_key="se-2-stream")
    create_lesson_with_subject(make_lesson, at(8, 30), at(10), "Алгоритми)", empty_specialty_group)
    create_lesson_with_subject(make_lesson, at(10, 30), at(12), "Алгоритми)", lecture_stream)

    seeded = api_client.get(reverse("my-disciplines-list")).json()
    assert [item["subject"] for item in seeded] == ["Алгоритми)"]

    # 3. Студент без групи з уже доданою дисципліною -> _filter_groups_for_student повертає всі групи (1025)
    student.group = None
    student.save(update_fields=["group"])
    response_no_group = api_client.get(reverse("my-disciplines-list"))
    assert response_no_group.status_code == status.HTTP_200_OK
    assert len(response_no_group.json()) == 1
