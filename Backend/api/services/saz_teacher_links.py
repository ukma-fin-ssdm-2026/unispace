"""Явне зіставлення викладачів САЗ; автоматичного злиття за ПІБ немає.

Примітка щодо використання ШІ: модуль підготовлено за допомогою ШІ.
Результати перевірок потрібно зафіксувати у PR.
"""

import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from api.models import Lesson, Notification, SazTeacherLink, User

PLACEHOLDER_EMAIL = re.compile(r"saz-teacher-[0-9a-f]{16}@saz\.invalid")


def validate_teacher_link(placeholder, teacher):
    if (
        not PLACEHOLDER_EMAIL.fullmatch(placeholder.email)
        or placeholder.external_identity_id
        or placeholder.role != User.RoleChoices.TEACHER
        or placeholder.full_name == "Викладач не вказаний"
    ):
        raise ValidationError({"placeholder": "Оберіть тимчасового викладача, створеного імпортом САЗ."})
    if (
        teacher.pk == placeholder.pk
        or teacher.role != User.RoleChoices.TEACHER
        or not teacher.is_active
        or not teacher.external_identity_id
        or teacher.email.lower().endswith("@saz.invalid")
    ):
        raise ValidationError({"teacher": "Оберіть активного викладача, який уже увійшов через Microsoft."})
    existing = SazTeacherLink.objects.filter(placeholder=placeholder).first()
    if existing is not None and existing.teacher_id != teacher.pk:
        raise ValidationError({"placeholder": "Цей запис САЗ уже зіставлено з іншим викладачем."})


@transaction.atomic
def link_saz_teacher(placeholder, teacher, actor):
    """Зберігає зіставлення, переносить заняття і внутрішні сповіщення атомарно.

    AuditLog та авторів минулих дій не змінює. Повтор того самого зіставлення безпечний.
    Блокування placeholder також використовує імпорт, щоб не повернути заняття старому користувачу.
    """
    if not actor.is_active or not (actor.is_superuser or actor.role == User.RoleChoices.DISPATCHER):
        raise PermissionDenied("Лише диспетчер або адміністратор може зіставляти викладачів.")
    placeholder = User.objects.select_for_update().get(pk=placeholder.pk)
    # Не блокуємо перевірки зовнішніх ключів на реального викладача під час імпорту.
    teacher = User.objects.select_for_update(no_key=True).get(pk=teacher.pk)
    validate_teacher_link(placeholder, teacher)
    link, _ = SazTeacherLink.objects.get_or_create(
        placeholder=placeholder, defaults={"teacher": teacher, "created_by": actor}
    )
    Lesson.objects.filter(teacher=placeholder).update(teacher=teacher)
    Notification.objects.filter(user=placeholder).update(user=teacher)
    if placeholder.is_active:
        placeholder.is_active = False
        placeholder.save(update_fields=["is_active"])
    return link
