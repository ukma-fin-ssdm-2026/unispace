"""
Примітка щодо використання ШІ:
Цей модуль написано за допомогою ШІ (Gemini).
ШІ використовувався для практичної адаптації та реалізації попередньо спланованого командою
CRUD-інтерфейсу під технічний стек нашого проєкту (Django REST Framework).
Зокрема, інструмент допоміг із генерацією OpenAPI-анотацій (@extend_schema), структуруванням
серіалізаторів та оформленням mock-даних згідно з вимогами підходу Code-First.
Увесь код верифіковано, перевірено на відповідність стандартам REST-семантики та затверджено Backend Lead.

Контракт оновлено під TDD (використання UUID та lesson_id).

CRUD аудиторій і бронювань дописано з допомогою ШІ (Claude) за docs/requirements
(FR-008, FR-011, FR-012, FR-015, FR-017, FR-020); перевірено ревʼю та тестами
test_rooms_crud.py і test_bookings_crud.py.
"""

from drf_spectacular.utils import extend_schema_serializer, OpenApiExample
from rest_framework import serializers
from .models import AuditLog, Room, User, AcademicGroup


# --- Узгоджена структура помилок ---
class ErrorDetailSerializer(serializers.Serializer):
    field = serializers.CharField(help_text="Поле з помилкою")
    message = serializers.CharField(help_text="Опис помилки")
    provided_value = serializers.JSONField(required=False)


class ErrorSchemaSerializer(serializers.Serializer):
    code = serializers.CharField(default="VALIDATION_ERROR")
    message = serializers.CharField()
    details = ErrorDetailSerializer(many=True, required=False)
    request_id = serializers.CharField(help_text="Ідентифікатор запиту; дублюється в заголовку X-Request-ID")
    documentation = serializers.URLField()


@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Приклад помилки валідації",
            value={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Запит містить невалідні поля",
                    "details": [{"field": "lesson_id", "message": "Обов'язкове поле."}],
                    "request_id": "req_9f2c4e1a7b3d",
                    "documentation": "https://api.unispace.com/docs/errors#validation",
                }
            },
        )
    ]
)
class ErrorResponseSerializer(serializers.Serializer):
    error = ErrorSchemaSerializer()


# --- Ресурс: Аудиторії (Rooms) ---
class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = [
            "id",
            "building",
            "number",
            "capacity",
            "board_type",
            "has_computers",
            "projector_working",
            "is_available",
        ]

        extra_kwargs = {
            "number": {"help_text": "Назва або номер аудиторії (напр., 4-230)"},
            "capacity": {"help_text": "Місткість (кількість посадкових місць)"},
        }


BOARD_TYPE_CHOICES = [
    ("крейдяна", "Крейдяна"),
    ("маркерна", "Маркерна"),
    ("інтерактивна", "Інтерактивна"),
]

MIN_ROOM_CAPACITY = 8
MAX_ROOM_CAPACITY = 150
MIN_BUILDING = 1
MAX_BUILDING = 9
MAX_ROOM_NUMBER_LENGTH = 10


class RoomWriteSerializer(serializers.ModelSerializer):
    """Вхідні дані для створення й редагування аудиторії диспетчером (FR-008)."""

    board_type = serializers.ChoiceField(
        choices=BOARD_TYPE_CHOICES,
        required=False,
        allow_blank=True,
        default="",
        help_text="Тип дошки (крейдяна, маркерна, інтерактивна або порожньо)",
    )

    class Meta:
        model = Room
        fields = ["building", "number", "capacity", "board_type", "projector_working", "has_computers", "is_available"]

        extra_kwargs = {
            "building": {"help_text": f"Номер корпусу (від {MIN_BUILDING} до {MAX_BUILDING})"},
            "number": {
                "max_length": MAX_ROOM_NUMBER_LENGTH,
                "help_text": "Назва або номер аудиторії (напр., 4-230)",
            },
            "capacity": {
                "min_value": MIN_ROOM_CAPACITY,
                "max_value": MAX_ROOM_CAPACITY,
                "help_text": f"Місткість (від {MIN_ROOM_CAPACITY} до {MAX_ROOM_CAPACITY} посадкових місць)",
            },
        }

    def validate_building(self, value):
        cleaned = value.strip()
        if not cleaned.isdigit() or not (MIN_BUILDING <= int(cleaned) <= MAX_BUILDING):
            raise serializers.ValidationError(f"Корпус має бути цілим числом від {MIN_BUILDING} до {MAX_BUILDING}.")
        return cleaned


class AvailableSlotsResponseSerializer(serializers.Serializer):
    room_id = serializers.UUIDField()
    date = serializers.DateField()
    available_slots = serializers.ListField(child=serializers.CharField())


# --- Валідатори GET-параметрів ---
class RoomQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=200, default=20, help_text="Кількість записів")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")
    capacity = serializers.IntegerField(min_value=1, required=False, help_text="Мінімальна місткість")
    building = serializers.CharField(required=False, help_text="Корпус")
    search = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        help_text="Пошук за частиною номера аудиторії (без урахування регістру)",
    )
    projector_working = serializers.BooleanField(
        required=False, allow_null=True, help_text="Лише аудиторії зі справним проєктором"
    )
    has_computers = serializers.BooleanField(required=False, allow_null=True, help_text="Лише аудиторії з комп'ютерами")


class AvailableSlotsQuerySerializer(serializers.Serializer):
    room_id = serializers.UUIDField(required=True)
    date = serializers.DateField(required=True)


class RoomAlternativesQuerySerializer(serializers.Serializer):
    """Параметри підбору вільних аудиторій для заміни (FR-010)."""

    min_capacity = serializers.IntegerField(
        min_value=1, required=False, help_text="Мінімальна місткість; за замовчуванням - місткість поточної аудиторії"
    )
    building = serializers.CharField(
        max_length=20, required=False, help_text="Бажаний корпус; за замовчуванням - корпус поточної аудиторії"
    )
    expand = serializers.BooleanField(
        required=False,
        default=False,
        help_text="false - лише бажаний корпус (FR-010); true - розширити пошук на інші корпуси",
    )


class RoomAlternativesResponseSerializer(serializers.Serializer):
    """Результат підбору: аудиторії та повідомлення, якщо варіантів немає (FR-010, US-10)."""

    building = serializers.CharField(help_text="Корпус, з якого почали пошук")
    expanded = serializers.BooleanField(help_text="Чи розширено пошук на інші корпуси")
    rooms = RoomSerializer(many=True, help_text="Вільні аудиторії: спершу бажаний корпус, далі найменша місткість")
    message = serializers.CharField(allow_null=True, help_text="Пояснення, якщо вільних аудиторій немає; інакше null")


class UserBookingsQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=200, default=10)
    next_cursor = serializers.CharField(required=False, help_text="Пагінація за курсором")


# --- Ресурс: Бронювання (Bookings) ---
@extend_schema_serializer(
    examples=[
        OpenApiExample(
            "Приклад вхідних даних для бронювання",
            value={
                "room_id": "123e4567-e89b-12d3-a456-426614174000",
                "lesson_id": "987f6543-e21b-34c1-b567-112233445566",
            },
        )
    ]
)
class BookingCreateSerializer(serializers.Serializer):
    room_id = serializers.UUIDField(help_text="ID аудиторії")
    lesson_id = serializers.UUIDField(help_text="ID заняття")


class BookingChangeRoomSerializer(serializers.Serializer):
    room_id = serializers.UUIDField(help_text="ID нової аудиторії")
    reason = serializers.CharField(required=False, allow_blank=True, default="", help_text="Причина зміни аудиторії")


class BookingCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=255,
        help_text="Причина скасування; записується в журнал аудиту (FR-017)",
    )


class BookingResponseSerializer(BookingCreateSerializer):
    id = serializers.UUIDField(read_only=True)
    status = serializers.ChoiceField(choices=["active", "cancelled"], read_only=True)
    title = serializers.CharField(source="lesson.subject", read_only=True, help_text="Назва дисципліни")
    start_time = serializers.DateTimeField(read_only=True)
    end_time = serializers.DateTimeField(read_only=True)


class SyncLogSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    started_at = serializers.DateTimeField(help_text="Час початку синхронізації")
    finished_at = serializers.DateTimeField(required=False, allow_null=True, help_text="Час завершення синхронізації")
    status = serializers.ChoiceField(
        choices=["in_progress", "success", "failed"], help_text="Поточний статус синхронізації"
    )
    trigger = serializers.ChoiceField(
        choices=["manual", "scheduled"], help_text="Джерело запуску (ручний диспетчером чи за розкладом)"
    )
    error_message = serializers.CharField(
        required=False, allow_null=True, help_text="Текст помилки парсингу або мережі, якщо статус failed"
    )


class SazImportRequestSerializer(serializers.Serializer):
    """Ручний імпорт розкладу САЗ (FR-004, FR-005): збережена сторінка САЗ або файл розкладу факультету (.docx)."""

    MAX_FILE_BYTES = 5 * 1024 * 1024

    file = serializers.FileField(
        help_text="HTML-сторінка розкладу з my.ukma.edu.ua/schedule/preview/... або файл розкладу Word .docx (до 5 МБ)"
    )
    semester_start = serializers.DateField(help_text="Будь-який день першого навчального тижня семестру")

    def validate_file(self, value):
        if value.size > self.MAX_FILE_BYTES:
            raise serializers.ValidationError("Файл завеликий: розклад має бути не більше 5 МБ.")
        return value


class SazImportSummarySerializer(serializers.Serializer):
    lessons_created = serializers.IntegerField()
    lessons_updated = serializers.IntegerField()
    bookings_created = serializers.IntegerField()
    conflicts_created = serializers.IntegerField()
    teachers_created = serializers.IntegerField()
    online_lessons = serializers.IntegerField()
    warnings = serializers.ListField(child=serializers.CharField())


class SyncResultSerializer(SyncLogSerializer):
    """Запис журналу синхронізації та підсумок імпорту (null, якщо імпорт не вдався)."""

    summary = SazImportSummarySerializer(allow_null=True)


# --- Ресурс: Розклад (Schedule) ---
class ScheduleQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False, help_text="Початок періоду (включно)")
    date_to = serializers.DateField(required=False, help_text="Кінець періоду (включно)")
    group_id = serializers.UUIDField(required=False, help_text="Група (лише для диспетчера)")
    limit = serializers.IntegerField(min_value=1, max_value=200, default=50, help_text="Кількість записів")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")

    def validate(self, attrs):
        date_from = attrs.get("date_from")
        date_to = attrs.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError("Початок періоду не може бути пізніше за його кінець.")
        return attrs


class ScheduleRoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = ["id", "building", "number"]


class ScheduleItemSerializer(serializers.Serializer):
    lesson_id = serializers.UUIDField()
    booking_id = serializers.UUIDField(
        allow_null=True, help_text="Активне бронювання заняття (для зміни аудиторії чи скасування) або null"
    )
    subject = serializers.CharField(help_text="Назва дисципліни")
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    group = serializers.CharField(help_text="Назва академічної групи")
    teacher = serializers.CharField(help_text="Імʼя викладача")
    room = ScheduleRoomSerializer(allow_null=True, help_text="Призначена аудиторія або null")
    room_assigned = serializers.BooleanField(help_text="false, якщо бронювання скасовано або його немає")
    room_changed = serializers.BooleanField(
        help_text="Маркер «Змінено»: аудиторію змінено менш ніж за 24 години до початку заняття"
    )


class AcademicGroupSerializer(serializers.ModelSerializer):
    """Академічна група для фільтрації розкладу диспетчером."""

    class Meta:
        model = AcademicGroup
        fields = ["id", "name"]


# --- Ресурс: Аудит-лог (AuditLog, FR-017) ---
class AuditLogQuerySerializer(serializers.Serializer):
    booking_id = serializers.UUIDField(required=False, help_text="Лише записи цього бронювання")
    room_id = serializers.UUIDField(required=False, help_text="Записи, де аудиторія була попередньою або новою")
    action = serializers.ChoiceField(
        choices=["room_changed", "cancelled"], required=False, help_text="Тип дії: перенесення чи скасування"
    )
    date_from = serializers.DateField(required=False, help_text="Початок періоду (включно)")
    date_to = serializers.DateField(required=False, help_text="Кінець періоду (включно)")
    limit = serializers.IntegerField(min_value=1, max_value=200, default=50, help_text="Кількість записів")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")

    def validate(self, attrs):
        date_from = attrs.get("date_from")
        date_to = attrs.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError("Початок періоду не може бути пізніше за його кінець.")
        return attrs


class AuditLogUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "full_name"]


class AuditLogEntrySerializer(serializers.ModelSerializer):
    """Запис аудиту лише для читання: хто, коли, з якої аудиторії в яку і чому (FR-017)."""

    booking_id = serializers.UUIDField(read_only=True)
    subject = serializers.CharField(source="booking.lesson.subject", read_only=True, help_text="Назва дисципліни")
    user = AuditLogUserSerializer(read_only=True, help_text="Автор дії")
    previous_room = ScheduleRoomSerializer(read_only=True, allow_null=True, help_text="Попередня аудиторія")
    new_room = ScheduleRoomSerializer(
        read_only=True, allow_null=True, help_text="Нова аудиторія; null для скасування бронювання"
    )

    class Meta:
        model = AuditLog
        fields = ["id", "booking_id", "subject", "action", "user", "previous_room", "new_room", "reason", "created_at"]


# --- Ресурс: Попередня пара в аудиторії (FR-019) ---
class PreviousLessonSerializer(serializers.Serializer):
    subject = serializers.CharField(help_text="Назва дисципліни")
    group = serializers.CharField(help_text="Назва академічної групи")
    teacher = serializers.CharField(help_text="ПІБ викладача попереднього заняття")
    start_time = serializers.DateTimeField(help_text="Початок попереднього заняття")
    end_time = serializers.DateTimeField(help_text="Завершення попереднього заняття")


class PreviousLessonResponseSerializer(serializers.Serializer):
    previous_lesson = PreviousLessonSerializer(
        allow_null=True, help_text="Попереднє заняття в цій аудиторії того ж дня або null"
    )
    message = serializers.CharField(
        allow_null=True, help_text="«Попередньої пари не було», якщо previous_lesson = null"
    )


# --- Ресурс: Мої дисципліни (StudentDiscipline) ---
class AvailableDisciplineSerializer(serializers.Serializer):
    subject = serializers.CharField(help_text="Назва дисципліни")
    groups = AcademicGroupSerializer(many=True, help_text="Доступні групи для цієї дисципліни")


class StudentDisciplineSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    subject = serializers.CharField(read_only=True)
    group = AcademicGroupSerializer(read_only=True)
    available_groups = AcademicGroupSerializer(many=True, read_only=True)


class StudentDisciplineCreateSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=255, help_text="Назва дисципліни")
    group_id = serializers.UUIDField(help_text="ID обраної групи")


class StudentDisciplineUpdateSerializer(serializers.Serializer):
    group_id = serializers.UUIDField(help_text="ID нової групи")


# --- Ресурс: Конфлікти імпорту із САЗ (US-09, FR-013, FR-014) ---
class ConflictQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=["open", "resolved", "all"],
        default="open",
        help_text="Невирішені (типово), вирішені або всі конфлікти",
    )
    limit = serializers.IntegerField(min_value=1, max_value=200, default=50, help_text="Кількість записів")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")


class ConflictLessonSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="ID заняття")
    subject = serializers.CharField(help_text="Назва дисципліни")
    group = serializers.CharField(help_text="Академічна група")
    teacher = serializers.CharField(allow_null=True, help_text="ПІБ викладача")
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    booking_id = serializers.UUIDField(allow_null=True, help_text="Активне бронювання заняття; null, якщо його немає")
    room = ScheduleRoomSerializer(allow_null=True, help_text="Поточна аудиторія заняття; null без бронювання")


class ConflictSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField(help_text="open - невирішений, resolved - вирішений")
    room = ScheduleRoomSerializer(help_text="Аудиторія, у якій виникла накладка")
    overlap_start = serializers.DateTimeField(help_text="Початок перетину занять")
    overlap_end = serializers.DateTimeField(help_text="Кінець перетину занять")
    detected_at = serializers.DateTimeField(help_text="Коли конфлікт виявлено під час імпорту")
    resolved_at = serializers.DateTimeField(allow_null=True)
    first_lesson = ConflictLessonSerializer(help_text="Заняття, що вже займало аудиторію")
    second_lesson = ConflictLessonSerializer(help_text="Заняття, яке не вдалося забронювати")


class ConflictListResponseSerializer(serializers.Serializer):
    conflicts = ConflictSerializer(many=True)
    message = serializers.CharField(allow_null=True, help_text="«Конфліктів не виявлено», якщо список порожній")


class ConflictAlternativesQuerySerializer(RoomAlternativesQuerySerializer):
    """Підбір вільної аудиторії для одного із занять конфлікту (FR-014, правила підбору FR-010)."""

    lesson_id = serializers.UUIDField(help_text="Заняття конфлікту, якому шукаємо іншу аудиторію")


class ConflictResolveSerializer(serializers.Serializer):
    lesson_id = serializers.UUIDField(help_text="Заняття з конфлікту, якому призначається нова аудиторія")
    room_id = serializers.UUIDField(help_text="Нова аудиторія для цього заняття")
    reason = serializers.CharField(required=False, allow_blank=True, default="", help_text="Причина (для аудит-логу)")


# --- Ресурс: Користувачі (Users, FR-003) ---
class UserListQuerySerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=User.RoleChoices.choices, required=False, help_text="Лише користувачі цієї ролі"
    )
    search = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        help_text="Пошук за частиною email або повного імені (без урахування регістру)",
    )
    limit = serializers.IntegerField(min_value=1, max_value=200, default=50, help_text="Кількість записів")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")


class ManagedUserSerializer(serializers.ModelSerializer):
    """Користувач для диспетчера: ідентифікація, роль і група (FR-003)."""

    group = serializers.PrimaryKeyRelatedField(read_only=True, help_text="Академічна група (для студентів)")

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "role", "group", "is_active"]
        read_only_fields = fields


class UserRoleUpdateSerializer(serializers.ModelSerializer):
    """Вхідні дані зміни ролі: лише `role`, інші поля облікового запису через API не редагуються."""

    class Meta:
        model = User
        fields = ["role"]
        extra_kwargs = {"role": {"required": True}}
