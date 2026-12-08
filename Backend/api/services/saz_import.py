"""
Імпорт розкладу САЗ у базу UniSpace (FR-004, FR-005, FR-013, REL-002).

Отримує результат saz_parser.parse_schedule і:
- створює академічні групи (окремо лекційний потік і практичні групи) та викладачів;
- розгортає кожен рядок розкладу на заняття за тижнями семестру (дата = понеділок 1-го тижня + тиждень + день);
- для занять в аудиторіях із довідника створює бронювання за замовчуванням (source = saz);
- якщо аудиторія на цей час уже зайнята, записує Conflict замість бронювання (FR-013).

Повторний імпорт того самого розкладу нічого не дублює: заняття шукаються за source_key, а наявне активне
бронювання заняття не змінюється (зокрема, якщо викладач уже переніс заняття в іншу аудиторію).
Увесь імпорт виконується однією транзакцією: якщо щось пішло не так, попередні дані лишаються (REL-002).

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude); поведінку перевіряють тести test_saz_import.py.
"""

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.contrib.auth.hashers import make_password
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from api.models import AcademicGroup, Booking, Conflict, Lesson, Room, SazTeacherLink, User

from . import conflicts, notifications
from .saz_parser import LECTURE

logger = logging.getLogger(__name__)

PLACEHOLDER_EMAIL_DOMAIN = "saz.invalid"


@dataclass
class ImportResult:
    lessons_created: int = 0
    lessons_updated: int = 0
    bookings_created: int = 0
    conflicts_created: int = 0
    teachers_created: int = 0
    online_lessons: int = 0
    warnings: list = field(default_factory=list)

    def as_dict(self):
        return {
            "lessons_created": self.lessons_created,
            "lessons_updated": self.lessons_updated,
            "bookings_created": self.bookings_created,
            "conflicts_created": self.conflicts_created,
            "teachers_created": self.teachers_created,
            "online_lessons": self.online_lessons,
            "warnings": list(self.warnings),
        }


def _digest(*parts):
    """Короткий стабільний ключ для source_key (не для безпеки). SHA-256, бо SHA-1 bandit і Sonar вважають слабким."""
    return hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:16]


def _group(schedule, group_label):
    base = f"{schedule.specialty}, {schedule.year} р.н."
    name = f"{base} (лекційний потік)" if group_label == LECTURE else f"{base}, група {group_label}"
    group, _ = AcademicGroup.objects.get_or_create(
        source_key=f"saz:group:{_digest(schedule.specialty, schedule.year, group_label)}",
        defaults={"name": name[:100]},
    )
    return group


def _teacher(name, result, cache):
    """
    Викладач за стабільною тимчасовою адресою САЗ та явним зіставленням із Microsoft.
    Примітка щодо використання ШІ: зіставлення уточнено за допомогою ШІ.
    """
    if name in cache:
        return cache[name]
    placeholder, created = User.objects.get_or_create(
        email=f"saz-teacher-{_digest(name)}@{PLACEHOLDER_EMAIL_DOMAIN}",
        defaults={"full_name": name, "role": User.RoleChoices.TEACHER, "password": make_password(None)},
    )
    # Увесь import_schedule вже працює всередині transaction.atomic().
    placeholder = User.objects.select_for_update().get(pk=placeholder.pk)
    if placeholder.role != User.RoleChoices.TEACHER or placeholder.external_identity_id:
        raise ValueError("Тимчасовий запис викладача САЗ має некоректну роль або прив'язку Microsoft")
    link = SazTeacherLink.objects.select_related("teacher").filter(placeholder=placeholder).first()
    teacher = link.teacher if link else placeholder
    if link and (not teacher.is_active or teacher.role != User.RoleChoices.TEACHER):
        raise ValueError("Зіставлений викладач САЗ неактивний або більше не має ролі викладача")
    if created:
        result.teachers_created += 1
    cache[name] = teacher
    return teacher


def _room(entry, cache):
    """Аудиторія з довідника за корпусом і номером; номер у довіднику може бути «223» або «1-223»."""
    if entry.room not in cache:
        building, number = entry.room
        cache[entry.room] = Room.objects.filter(building=building, number__in=[number, f"{building}-{number}"]).first()
    return cache[entry.room]


def _book_or_record_conflict(lesson, room, result):
    if lesson.bookings.filter(status=Booking.BookingStatus.ACTIVE).exists():
        return  # бронювання вже є (з попереднього імпорту або змінене викладачем) - не чіпаємо
    try:
        with transaction.atomic():
            Booking.objects.create(lesson=lesson, room=room, source=Booking.BookingSource.SAZ)
        result.bookings_created += 1
        return
    except IntegrityError:
        pass

    # Бронювання не створилось: або аудиторія зайнята на цей час (ExclusionConstraint), або інше обмеження.
    start = timezone.make_aware(datetime.combine(lesson.date, lesson.start_time))
    end = timezone.make_aware(datetime.combine(lesson.date, lesson.end_time))
    other = (
        Booking.objects.filter(room=room, status=Booking.BookingStatus.ACTIVE, start_time__lt=end, end_time__gt=start)
        .exclude(lesson=lesson)
        .select_related("lesson")
        .first()
    )
    if other is None:
        return
    conflict, created = Conflict.objects.get_or_create(
        first_lesson=other.lesson,
        second_lesson=lesson,
        room=room,
        defaults={"overlap_start": max(start, other.start_time), "overlap_end": min(end, other.end_time)},
    )
    if created:
        result.conflicts_created += 1
        conflicts.notify_teachers(conflict)  # FR-016: лише для нового конфлікту, повторний імпорт не дублює


def _calculate_lesson_date(week_one_monday, week, weekday):
    """Обчислює точну дату заняття для конкретного тижня."""
    return week_one_monday + timedelta(weeks=week - 1, days=weekday)


def _generate_lesson_source_key(schedule, entry, lesson_date):
    """Генерує унікальний ключ заняття для уникнення дублів."""
    return "saz:lesson:" + _digest(
        schedule.specialty,
        schedule.year,
        entry.group,
        lesson_date,
        entry.start,
        entry.subject,
        entry.teacher,
    )


def _upsert_lesson(key, entry, lesson_date, teacher, group, result):
    """
    Створює заняття або оновлює вже імпортоване з тим самим source_key і рахує його в result.
    Повторний імпорт того самого розкладу лише оновлює заняття, тож дублікатів не буде.
    """
    lesson, created = Lesson.objects.update_or_create(
        source_key=key,
        defaults={
            "subject": entry.subject[:255],
            "date": lesson_date,
            "start_time": entry.start,
            "end_time": entry.end,
            "teacher": teacher,
            "group": group,
        },
    )
    if created:
        result.lessons_created += 1
    else:
        result.lessons_updated += 1
    return lesson


def import_schedule(schedule, semester_start: date):
    """Імпортує розклад; semester_start - будь-який день першого навчального тижня семестру."""
    week_one_monday = semester_start - timedelta(days=semester_start.weekday())
    result = ImportResult(warnings=list(schedule.warnings))
    teachers, rooms = {}, {}
    unknown_rooms = set()

    with transaction.atomic():
        # Однаковий порядок блокування викладачів для імпортів із різним порядком рядків.
        for name in sorted({entry.teacher or "Викладач не вказаний" for entry in schedule.entries}):
            _teacher(name, result, teachers)
        for entry in schedule.entries:
            group = _group(schedule, entry.group)
            teacher = _teacher(entry.teacher or "Викладач не вказаний", result, teachers)
            room = _room(entry, rooms) if entry.room else None
            if room is None and not entry.online_only and (entry.room or entry.room_raw):
                # «1-225» і «1-225 /онлайн» - та сама аудиторія, тож у попередженні вона одна
                unknown_rooms.add("-".join(entry.room) if entry.room else entry.room_raw)
            if entry.online_only:
                result.online_lessons += len(entry.weeks)

            for week in entry.weeks:
                lesson_date = _calculate_lesson_date(week_one_monday, week, entry.weekday)
                key = _generate_lesson_source_key(schedule, entry, lesson_date)

                lesson = _upsert_lesson(key, entry, lesson_date, teacher, group, result)
                if room is not None:
                    _book_or_record_conflict(lesson, room, result)

    for raw in sorted(unknown_rooms):
        result.warnings.append(f"Аудиторію «{raw}» не знайдено в довіднику: заняття імпортовано без бронювання")
    return result


def run_sync(content, semester_start: date, trigger=None):
    """
    Одна спроба синхронізації (FR-005): журнал SyncLog in_progress -> success / failed.
    content - завантажений файл розкладу (bytes: HTML-сторінка САЗ або .docx) або вже декодований HTML (str).
    Помилка розбору чи імпорту не змінює вже імпортовані дані (REL-002) і записується в журнал.
    Повертає (sync_log, ImportResult або None).
    """
    from api.models import SyncLog

    from .saz_parser import SazParseError, parse_schedule_file

    log = SyncLog.objects.create(
        status=SyncLog.SyncStatus.IN_PROGRESS,
        trigger=trigger or SyncLog.SyncTrigger.MANUAL,
    )
    try:
        result = import_schedule(parse_schedule_file(content), semester_start)
    except (SazParseError, ValueError) as error:
        # Очікувана помилка даних: зрозуміле повідомлення для диспетчера, наявні дані не змінено.
        log.status = SyncLog.SyncStatus.FAILED
        log.error_message = str(error)
        result = None
    except Exception as error:
        # REL-H07: неочікуваний збій (наприклад, база) не має лишати журнал у in_progress.
        # Швидка відмова: журнал закриваємо як failed, деталі - лише в лог сервера, а виняток передаємо далі.
        logger.exception("Неочікувана помилка імпорту САЗ (SyncLog %s)", log.pk)
        _mark_failed(log, f"Неочікувана помилка імпорту: {type(error).__name__}")
        _notify_failure(log)
        raise
    else:
        log.status = SyncLog.SyncStatus.SUCCESS
    log.finished_at = timezone.now()
    log.save(update_fields=["status", "error_message", "finished_at"])
    if log.status == SyncLog.SyncStatus.FAILED:
        _notify_failure(log)
    return log, result


def _mark_failed(log, message):
    """Переводить журнал у failed; якщо недоступна й сама база, лише логує, щоб не сховати початкову помилку."""
    log.status = log.SyncStatus.FAILED
    log.error_message = message
    log.finished_at = timezone.now()
    fields = {"status": log.status, "error_message": message, "finished_at": log.finished_at}
    try:
        type(log).objects.filter(pk=log.pk).update(**fields)
    except DatabaseError:
        logger.exception("Не вдалося позначити SyncLog %s як failed", log.pk)


def _notify_failure(log):
    """REL-002: диспетчери дізнаються про збій; помилка самого сповіщення не маскує результат синхронізації."""
    try:
        notifications.notify_dispatchers_sync_failed(log)
    except DatabaseError:
        logger.exception("Не вдалося сповістити диспетчерів про невдалу синхронізацію %s", log.pk)
