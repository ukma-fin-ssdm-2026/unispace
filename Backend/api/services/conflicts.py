"""
Конфлікти аудиторій, виявлені під час імпорту розкладу із САЗ (US-09, FR-013, FR-014, FR-016).

Імпорт (saz_import) реєструє Conflict, коли заняття не можна забронювати в його аудиторії, бо вона вже
зайнята іншим заняттям на той самий час: перше заняття тримає аудиторію, друге лишається без бронювання.
Цей модуль:
- сповіщає викладачів обох занять про новий конфлікт (FR-016);
- розв'язує конфлікт за рішенням диспетчера (FR-014): одне із занять отримує іншу аудиторію, а друге - звільнену
  аудиторію конфлікту. Предмет, група й час занять не змінюються (розклад у САЗ лишається джерелом істини).

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude) за US-09, FR-013, FR-014 і FR-016;
поведінку перевіряють тести test_conflicts_api.py і test_saz_import.py.
"""

from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from api.models import AuditLog, Booking, Conflict, Notification

from . import bookings

CONFLICT_NOTIFICATION = "conflict_detected"


class ConflictResolutionError(Exception):
    """
    Конфлікт не можна розв'язати так, як просить диспетчер. field - поле запиту, у якому помилка
    (тоді це 400), або None, якщо заважає стан самого конфлікту (уже вирішено - 409).
    """

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


class ConflictRoomStillBusyError(Exception):
    """Нову аудиторію або звільнену аудиторію конфлікту на цей час уже займає інше заняття."""


def _lesson_label(lesson):
    return f"«{lesson.subject}» ({lesson.group.name})"


def notify_teachers(conflict):
    """FR-016: сповіщення викладачам обох занять з аудиторією, датою, часом і заняттями конфлікту."""
    start = timezone.localtime(conflict.overlap_start)
    end = timezone.localtime(conflict.overlap_end)
    message = (
        f"Накладка в аудиторії {conflict.room.number} (корпус {conflict.room.building}): "
        f"{start:%d.%m.%Y %H:%M}–{end:%H:%M}, "
        f"заняття {_lesson_label(conflict.first_lesson)} і {_lesson_label(conflict.second_lesson)}. "
        "Диспетчер призначить одному з них іншу аудиторію."
    )
    teachers = {conflict.first_lesson.teacher, conflict.second_lesson.teacher} - {None}
    Notification.objects.bulk_create(
        [Notification(user=teacher, type=CONFLICT_NOTIFICATION, message=message) for teacher in teachers]
    )


def busy_room_ids(conflict, lesson):
    """
    FR-014: ID аудиторій, які не можна запропонувати заняттю lesson для розв'язання конфлікту: зайняті іншими
    активними бронюваннями на час заняття (перетин [start, end), пари впритул не заважають) і сама аудиторія
    конфлікту - її залишає або отримує друге заняття.
    """
    start = timezone.make_aware(datetime.combine(lesson.date, lesson.start_time))
    end = timezone.make_aware(datetime.combine(lesson.date, lesson.end_time))
    busy = set(
        Booking.objects.filter(status=Booking.BookingStatus.ACTIVE, start_time__lt=end, end_time__gt=start)
        .exclude(lesson=lesson)
        .values_list("room_id", flat=True)
    )
    busy.add(conflict.room_id)
    return busy


def _active_booking(lesson):
    return lesson.bookings.filter(status=Booking.BookingStatus.ACTIVE).first()


def resolve(conflict, lesson, new_room, reason, user):
    """
    FR-014: заняття lesson (одне з двох у конфлікті) отримує аудиторію new_room, інше заняття без бронювання
    отримує звільнену аудиторію конфлікту, конфлікт позначається вирішеним. Усе - однією транзакцією:
    якщо будь-яка аудиторія на цей час зайнята, нічого не змінюється.
    """
    if conflict.status == Conflict.ConflictStatus.RESOLVED:
        raise ConflictResolutionError("Конфлікт уже вирішено")
    if lesson.pk not in (conflict.first_lesson_id, conflict.second_lesson_id):
        raise ConflictResolutionError("Заняття не належить до цього конфлікту", field="lesson_id")
    other = conflict.second_lesson if lesson.pk == conflict.first_lesson_id else conflict.first_lesson
    reason = reason or "Розв'язання конфлікту аудиторій після імпорту із САЗ"

    try:
        with transaction.atomic():
            booking = _active_booking(lesson)
            if booking is not None:
                if booking.room_id == new_room.pk:
                    raise ConflictResolutionError("Заняття вже в цій аудиторії", field="room_id")
                bookings.change_booking_room(booking, new_room, reason, user)
            else:
                booking = Booking.objects.create(lesson=lesson, room=new_room, user=user)
                AuditLog.objects.create(
                    booking=booking,
                    user=user,
                    action="room_changed",
                    previous_room=conflict.room,
                    new_room=new_room,
                    reason=reason,
                )
            if _active_booking(other) is None:
                # Друге заняття не мало бронювання саме через конфлікт - тепер аудиторія конфлікту вільна.
                Booking.objects.create(lesson=other, room=conflict.room, source=Booking.BookingSource.SAZ)
            conflict.status = Conflict.ConflictStatus.RESOLVED
            conflict.resolved_at = timezone.now()
            conflict.save(update_fields=["status", "resolved_at"])
    except (IntegrityError, bookings.BookingConflictError) as error:
        raise ConflictRoomStillBusyError(
            "Аудиторія на цей час уже зайнята іншим заняттям; оберіть іншу аудиторію"
        ) from error
    return conflict
