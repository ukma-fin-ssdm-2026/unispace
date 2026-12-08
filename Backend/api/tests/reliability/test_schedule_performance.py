"""
Навантажувальний тест тижневого розкладу (PERF-001, QA-01).

Перевіряє, що p95 часу відповіді GET /api/v1/schedule/ не перевищує 500 мс
при зверненні 100 студентів до тижневого розкладу на наборі з 300 аудиторій.
Тест працює зі справжньою базою PostgreSQL (див. conftest.py).

Примітка щодо використання ШІ: тест написано за допомогою ШІ (Gemini) на основі
моделей api/models.py та вимог docs/api/quality-attributes.md; локальний запуск
`pytest` і перевірку в CI виконує Мельник Дар'я.
"""

import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as dt_time, timedelta

import pytest
from django.db import connections
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from api.models import AcademicGroup, Booking, Lesson, Room, User

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.req("PERF-001"),
]

# ==========================================
# Параметри навантажувального сценарію
# ==========================================

ROOMS_COUNT = 300
GROUPS_COUNT = 10
STUDENTS_COUNT = 100
# Обмежуємо пул потоків, щоб зменшити штучну конкуренцію за GIL в одному процесі pytest
# і не перевищити ліміт max_connections у PostgreSQL
MAX_CONCURRENT_WORKERS = 10
P95_LIMIT_MS = 500.0

WEEK_START_DATE = date(2026, 10, 19)
WEEK_END_DATE = date(2026, 10, 25)
STUDY_DAYS_COUNT = 5
DAILY_TIME_SLOTS = (
    (dt_time(8, 30), dt_time(9, 50)),
    (dt_time(10, 0), dt_time(11, 20)),
    (dt_time(11, 40), dt_time(13, 0)),
)


# ==========================================
# Допоміжні функції
# ==========================================


def calculate_p95(latencies_ms):
    """Обчислює 95-й перцентиль (p95) часу відповіді в мілісекундах."""
    sorted_values = sorted(latencies_ms)
    percentile_index = max(0, math.ceil(len(sorted_values) * 0.95) - 1)
    return sorted_values[percentile_index]


def seed_weekly_schedule_dataset():
    """Створює 300 аудиторій, 10 груп, тижневий розклад із бронюваннями та 100 студентів."""
    rooms = Room.objects.bulk_create(
        [
            Room(
                building=str((room_index % 6) + 1),
                number=f"{(room_index % 6) + 1}-{100 + room_index}",
                capacity=30,
                is_available=True,
            )
            for room_index in range(ROOMS_COUNT)
        ]
    )

    groups = AcademicGroup.objects.bulk_create(
        [
            AcademicGroup(
                name=f"КН, 3 р.н., група {group_index}",
                source_key=f"perf-group-{group_index}",
            )
            for group_index in range(1, GROUPS_COUNT + 1)
        ]
    )

    teacher = User.objects.create(
        email="perf_teacher@ukma.edu.ua",
        full_name="Викладач Навантаження",
        role=User.RoleChoices.TEACHER,
    )

    lessons_to_create = []
    lesson_counter = 0
    for group in groups:
        for day_offset in range(STUDY_DAYS_COUNT):
            lesson_date = WEEK_START_DATE + timedelta(days=day_offset)
            for slot_index, (slot_start, slot_end) in enumerate(DAILY_TIME_SLOTS, start=1):
                lesson_counter += 1
                lessons_to_create.append(
                    Lesson(
                        source_key=f"perf-lesson-{lesson_counter}",
                        subject=f"Дисципліна {slot_index}",
                        date=lesson_date,
                        start_time=slot_start,
                        end_time=slot_end,
                        teacher=teacher,
                        group=group,
                    )
                )

    lessons = Lesson.objects.bulk_create(lessons_to_create)

    # bulk_create не викликає Booking.save(), тому start_time та end_time формуємо явно
    bookings_to_create = []
    for lesson_index, lesson in enumerate(lessons):
        booking_start = timezone.make_aware(datetime.combine(lesson.date, lesson.start_time))
        booking_end = timezone.make_aware(datetime.combine(lesson.date, lesson.end_time))
        bookings_to_create.append(
            Booking(
                lesson=lesson,
                room=rooms[lesson_index],
                user=teacher,
                start_time=booking_start,
                end_time=booking_end,
                status=Booking.BookingStatus.ACTIVE,
                source=Booking.BookingSource.SAZ,
            )
        )

    Booking.objects.bulk_create(bookings_to_create)

    students = User.objects.bulk_create(
        [
            User(
                email=f"perf_student_{student_index}@ukma.edu.ua",
                full_name=f"Студент {student_index}",
                role=User.RoleChoices.STUDENT,
                group=groups[student_index % len(groups)],
            )
            for student_index in range(STUDENTS_COUNT)
        ]
    )
    return students


# ==========================================
# Тест продуктивності (PERF-001)
# ==========================================


def test_weekly_schedule_p95_under_500ms_for_100_users():
    students = seed_weekly_schedule_dataset()
    schedule_url = reverse("schedule")
    query_params = {
        "date_from": WEEK_START_DATE.isoformat(),
        "date_to": WEEK_END_DATE.isoformat(),
    }
    expected_lessons_count = STUDY_DAYS_COUNT * len(DAILY_TIME_SLOTS)

    # Прогрівочний запит перед вимірюванням (ініціалізація роутера й ORM)
    warmup_client = APIClient()
    warmup_client.force_authenticate(user=students[0])
    warmup_response = warmup_client.get(schedule_url, query_params)
    assert warmup_response.status_code == status.HTTP_200_OK
    assert len(warmup_response.json()) == expected_lessons_count

    def fetch_student_schedule(student_user):
        client = APIClient()
        client.force_authenticate(user=student_user)
        started_at = time.perf_counter()
        try:
            response = client.get(schedule_url, query_params)
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            return response.status_code, len(response.json()), elapsed_ms
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_WORKERS) as executor:
        results = list(executor.map(fetch_student_schedule, students))

    status_codes = [code for code, _, _ in results]
    lesson_counts = [count for _, count, _ in results]
    latencies_ms = [elapsed for _, _, elapsed in results]
    p95_ms = calculate_p95(latencies_ms)

    assert all(code == status.HTTP_200_OK for code in status_codes)
    assert all(count == expected_lessons_count for count in lesson_counts)
    assert p95_ms <= P95_LIMIT_MS, f"p95 перевищив {P95_LIMIT_MS:.0f} мс: {p95_ms:.1f} мс"
