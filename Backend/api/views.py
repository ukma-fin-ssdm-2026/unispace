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

Підбір вільних аудиторій (BookingAlternativesAPIView) згенеровано ШІ (Claude) за тестами
test_room_alternatives.py, які закомічено раніше за реалізацію.
"""

from django.db import connection, transaction
from django.db.utils import DatabaseError
from django.db.models import Prefetch, Q
from django.db.models import ProtectedError
from drf_spectacular.utils import extend_schema

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, serializers
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated

from .models import AuditLog, Room, Booking, Conflict, Lesson, SyncLog, User, AcademicGroup, StudentDiscipline
from api.services import bookings, conflicts, saz_import, schedule, users as user_service
from api.request_id import get_request_id
from api.services.room_suggestions import suggest_rooms
from api.services.room_occupancy import get_previous_booking

from api.services.available_slots import find_free_slots, get_occupied_intervals

from .serializers import (
    RoomSerializer,
    AvailableSlotsResponseSerializer,
    BookingCreateSerializer,
    BookingResponseSerializer,
    BookingCancelSerializer,
    ErrorResponseSerializer,
    RoomQuerySerializer,
    AvailableSlotsQuerySerializer,
    UserBookingsQuerySerializer,
    SyncLogSerializer,
    ScheduleItemSerializer,
    ScheduleQuerySerializer,
    RoomWriteSerializer,
    BookingChangeRoomSerializer,
    RoomAlternativesQuerySerializer,
    SazImportRequestSerializer,
    SyncResultSerializer,
    RoomAlternativesResponseSerializer,
    AuditLogQuerySerializer,
    AuditLogEntrySerializer,
    PreviousLessonResponseSerializer,
    AcademicGroupSerializer,
    StudentDisciplineSerializer,
    StudentDisciplineUpdateSerializer,
    StudentDisciplineCreateSerializer,
    AvailableDisciplineSerializer,
    ConflictQuerySerializer,
    ConflictAlternativesQuerySerializer,
    ConflictListResponseSerializer,
    ConflictResolveSerializer,
    ConflictSerializer,
    ManagedUserSerializer,
    UserListQuerySerializer,
    UserRoleUpdateSerializer,
)

# Межі дня стали константами в межах рефакторингу технікою Replace Magic Number with Constant
DEFAULT_DAY_START_TIME = "08:00"
DEFAULT_DAY_END_TIME = "20:00"

# ==========================================
# Дозволи (Permissions)
# ==========================================


def has_allowed_role(user, allowed_roles):
    """Check authentication and role."""
    return bool(user and user.is_authenticated and getattr(user, "role", None) in allowed_roles)


class IsStudent(BasePermission):
    message = "Only students can manage personal disciplines."

    def has_permission(self, request, view):
        return has_allowed_role(request.user, ("student",))


class IsTeacherOrDispatcher(BasePermission):
    """
    Only authenticated teachers and dispatchers
    can create or delete bookings.
    """

    message = "Only teachers and dispatchers can manage bookings."

    def has_permission(self, request, view):
        return has_allowed_role(
            request.user,
            ("teacher", "dispatcher"),
        )


class IsDispatcher(BasePermission):
    message = "Only dispatchers can access sync logs."

    def has_permission(self, request, view):
        return has_allowed_role(
            request.user,
            ("dispatcher",),
        )


# ==========================================
# Допоміжні функції (Форматування відповідей)
# ==========================================


def get_validation_error_response(errors):
    return {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "Запит містить невалідні поля",
            "details": [{"field": k, "message": v[0]} for k, v in errors.items()],
            "request_id": get_request_id(),
            "documentation": "https://api.unispace.com/docs/errors#validation",
        }
    }


# Допоміжна функція для відповідей з помилками, які не є помилками валідації (403, 404, 409)
def get_error_response(code, message, anchor):
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": get_request_id(),
            "documentation": f"https://api.unispace.com/docs/errors#{anchor}",
        }
    }


def not_found_response(entity, pk):
    message = f"{entity} з ID {pk} не знайдено"
    return Response(get_error_response("NOT_FOUND", message, "not-found"), status=status.HTTP_404_NOT_FOUND)


def conflict_response(message):
    return Response(get_error_response("CONFLICT", message, "conflict"), status=status.HTTP_409_CONFLICT)


def forbidden_response(message):
    return Response(get_error_response("FORBIDDEN", message, "forbidden"), status=status.HTTP_403_FORBIDDEN)


def unknown_reference_response(field, entity):
    """400 для ID у тілі запиту, за яким у базі нічого немає."""
    errors = {field: [f"{entity} з таким ID не знайдено."]}
    return Response(get_validation_error_response(errors), status=status.HTTP_400_BAD_REQUEST)


def can_manage_lesson(user, lesson):
    """Диспетчер керує будь-якими заняттями, викладач - лише власними."""
    return user.role == User.RoleChoices.DISPATCHER or lesson.teacher_id == user.id


NO_PREVIOUS_LESSON_MESSAGE = "Попередньої пари не було"

# ==========================================
# API Аудиторій (Rooms)
# ==========================================


class RoomListAPIView(APIView):
    def get_permissions(self):
        # Перегляд аудиторій відкритий усім, створення - лише диспетчеру (FR-008).
        if self.request.method == "POST":
            return [IsDispatcher()]
        return [AllowAny()]

    @extend_schema(
        summary="Отримати список аудиторій",
        parameters=[RoomQuerySerializer],
        responses={200: RoomSerializer(many=True), 400: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = RoomQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)

        rooms = Room.objects.all()

        capacity_filter = query.validated_data.get("capacity")
        if capacity_filter:
            rooms = rooms.filter(capacity__gte=capacity_filter)

        building_filter = query.validated_data.get("building")
        if building_filter:
            rooms = rooms.filter(building=building_filter)

        search_filter = query.validated_data.get("search", "").strip()
        if search_filter:
            rooms = rooms.filter(number__icontains=search_filter)

        projector_filter = query.validated_data.get("projector_working")
        if projector_filter is not None:
            rooms = rooms.filter(projector_working=projector_filter)

        computers_filter = query.validated_data.get("has_computers")
        if computers_filter is not None:
            rooms = rooms.filter(has_computers=computers_filter)

        offset = query.validated_data.get("offset", 0)
        limit = query.validated_data.get("limit", 20)
        rooms = rooms[offset : offset + limit]

        serializer = RoomSerializer(rooms, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Створити аудиторію",
        request=RoomWriteSerializer,
        responses={201: RoomSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer},
    )
    def post(self, request, format=None):
        serializer = RoomWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        room = serializer.save()
        return Response(RoomSerializer(room).data, status=status.HTTP_201_CREATED)


class RoomDetailAPIView(APIView):
    def get_permissions(self):
        # Перегляд відкритий усім, редагування і видалення - лише диспетчеру (FR-008).
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsDispatcher()]

    @extend_schema(
        summary="Отримати аудиторію",
        responses={200: RoomSerializer, 404: ErrorResponseSerializer},
    )
    def get(self, request, pk, format=None):
        room = Room.objects.filter(pk=pk).first()
        if room is None:
            return not_found_response("Аудиторію", pk)

        return Response(RoomSerializer(room).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Оновити аудиторію",
        request=RoomWriteSerializer,
        responses={
            200: RoomSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
        },
    )
    def patch(self, request, pk, format=None):
        room = Room.objects.filter(pk=pk).first()
        if room is None:
            return not_found_response("Аудиторію", pk)

        serializer = RoomWriteSerializer(room, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        room = serializer.save()
        return Response(RoomSerializer(room).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Видалити аудиторію",
        description="Аудиторію з бронюваннями, конфліктами чи записами аудиту видалити не можна.",
        responses={204: None, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer, 409: ErrorResponseSerializer},
    )
    def delete(self, request, pk, format=None):
        room = Room.objects.filter(pk=pk).first()
        if room is None:
            return not_found_response("Аудиторію", pk)

        try:
            room.delete()
        except ProtectedError:
            return conflict_response("Аудиторію не можна видалити: з нею повʼязані бронювання або записи аудиту")

        return Response(status=status.HTTP_204_NO_CONTENT)


class AvailableSlotsAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Пошук вільних слотів",
        parameters=[AvailableSlotsQuerySerializer],
        responses={
            200: AvailableSlotsResponseSerializer,
            400: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request, format=None):
        query = AvailableSlotsQuerySerializer(data=request.query_params)

        if not query.is_valid():
            return Response(
                get_validation_error_response(query.errors),
                status=status.HTTP_400_BAD_REQUEST,
            )

        room_id = query.validated_data["room_id"]
        selected_date = query.validated_data["date"]

        # Перевіряємо, чи існує аудиторія
        room = Room.objects.filter(pk=room_id).first()

        if room is None:
            return not_found_response("Аудиторію", room_id)

        # Недоступна аудиторія не має вільних слотів
        if not room.is_available:
            return Response(
                {
                    "room_id": room_id,
                    "date": selected_date,
                    "available_slots": [],
                },
                status=status.HTTP_200_OK,
            )

        occupied_intervals = get_occupied_intervals(room, selected_date)
        free_slots = find_free_slots(occupied_intervals, DEFAULT_DAY_START_TIME, DEFAULT_DAY_END_TIME)

        return Response(
            {
                "room_id": room_id,
                "date": selected_date,
                "available_slots": free_slots,
            },
            status=status.HTTP_200_OK,
        )


class BookingListCreateAPIView(APIView):
    permission_classes = [IsTeacherOrDispatcher]

    @extend_schema(
        summary="Створити бронювання",
        request=BookingCreateSerializer,
        responses={
            201: BookingResponseSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def post(self, request, format=None):
        serializer = BookingCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        lesson = Lesson.objects.filter(pk=serializer.validated_data["lesson_id"]).first()
        if lesson is None:
            return unknown_reference_response("lesson_id", "Заняття")

        room = Room.objects.filter(pk=serializer.validated_data["room_id"]).first()
        if room is None:
            return unknown_reference_response("room_id", "Аудиторію")

        if not can_manage_lesson(request.user, lesson):
            return forbidden_response("Викладач може бронювати аудиторії лише для власних занять")

        if not room.is_available:
            return conflict_response("Аудиторія недоступна для використання")

        try:
            booking = bookings.create_booking(lesson, room, request.user)
            return Response(BookingResponseSerializer(booking).data, status=status.HTTP_201_CREATED)
        except bookings.BookingConflictError as e:
            return conflict_response(str(e))


class BookingDetailAPIView(APIView):
    permission_classes = [IsTeacherOrDispatcher]

    @extend_schema(
        summary="Отримати бронювання",
        responses={200: BookingResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer},
    )
    def get(self, request, pk, format=None):
        booking = Booking.objects.select_related("lesson").filter(pk=pk).first()
        if booking is None:
            return not_found_response("Бронювання", pk)

        if not can_manage_lesson(request.user, booking.lesson):
            return forbidden_response("Викладач бачить лише бронювання власних занять")

        return Response(BookingResponseSerializer(booking).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Скасувати бронювання",
        description=(
            "Бронювання не видаляється: отримує статус cancelled, у журнал аудиту додається запис "
            "(за потреби з причиною скасування). "
            "Для заняття, що вже закінчилося, скасування недоступне (409)."
        ),
        request=BookingCancelSerializer,
        responses={
            204: None,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def delete(self, request, pk, format=None):
        booking = Booking.objects.select_related("lesson", "room").filter(pk=pk).first()
        if booking is None:
            return not_found_response("Бронювання", pk)

        if not can_manage_lesson(request.user, booking.lesson):
            return forbidden_response("Викладач може скасовувати лише бронювання власних занять")

        form = BookingCancelSerializer(data=request.data)
        if not form.is_valid():
            return Response(get_validation_error_response(form.errors), status=status.HTTP_400_BAD_REQUEST)
        try:
            bookings.cancel_booking(booking, request.user, form.validated_data["reason"])
        except bookings.LessonAlreadyPassedError as error:
            return conflict_response(str(error))
        return Response(status=status.HTTP_204_NO_CONTENT)


class BookingAlternativesAPIView(APIView):
    permission_classes = [IsTeacherOrDispatcher]

    @extend_schema(
        summary="Підібрати вільні аудиторії для заміни",
        description=(
            "Аудиторії, вільні на час заняття: доступні, не менші за потрібну місткість і без активних бронювань, "
            "що перетинаються з заняттям (FR-010). Початковий пошук обмежено бажаним корпусом; якщо там варіантів "
            "немає, у відповіді є повідомлення з пропозицією повторити запит з expand=true. Після розширення спершу "
            "йде бажаний корпус, далі - найменша достатня місткість."
        ),
        parameters=[RoomAlternativesQuerySerializer],
        responses={
            200: RoomAlternativesResponseSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def get(self, request, pk, format=None):
        booking = Booking.objects.select_related("lesson", "room").filter(pk=pk).first()
        if booking is None:
            return not_found_response("Бронювання", pk)

        if not can_manage_lesson(request.user, booking.lesson):
            return forbidden_response("Викладач може підбирати аудиторії лише для власних занять")

        query = RoomAlternativesQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)

        if booking.status != Booking.BookingStatus.ACTIVE:
            return conflict_response("Для скасованого бронювання аудиторію не підбирають")

        building = query.validated_data.get("building", booking.room.building)
        expanded = query.validated_data["expand"]
        candidates = Room.objects.all() if expanded else Room.objects.filter(building=building)
        rooms = suggest_rooms(
            candidates,
            min_capacity=query.validated_data.get("min_capacity", booking.room.capacity),
            busy_room_ids=bookings.busy_room_ids(booking),
            preferred_building=building,
        )

        message = None
        if not rooms and expanded:
            message = "Вільних аудиторій потрібної місткості немає в жодному корпусі."
        elif not rooms:
            message = (
                f"У корпусі {building} немає вільних аудиторій потрібної місткості. "
                "Щоб побачити варіанти в інших корпусах, повторіть запит з expand=true."
            )

        result = {"building": building, "expanded": expanded, "rooms": rooms, "message": message}
        return Response(RoomAlternativesResponseSerializer(result).data, status=status.HTTP_200_OK)


class BookingPreviousLessonAPIView(APIView):
    permission_classes = [IsTeacherOrDispatcher]

    @extend_schema(
        summary="Попередня пара в аудиторії",
        description=(
            "Блок «Попередня пара» для заняття (FR-019): дисципліна, група й ПІБ викладача заняття, яке було "
            "в тій самій аудиторії того ж дня безпосередньо перед цим (скасовані бронювання не враховуються). "
            "Якщо такого заняття не було, previous_lesson = null, а message містить «Попередньої пари не було»."
        ),
        responses={
            200: PreviousLessonResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def get(self, request, pk, format=None):
        booking = Booking.objects.select_related("lesson").filter(pk=pk).first()
        if booking is None:
            return not_found_response("Бронювання", pk)

        if not can_manage_lesson(request.user, booking.lesson):
            return forbidden_response("Викладач бачить попередню пару лише для власних занять")

        if booking.status != Booking.BookingStatus.ACTIVE:
            return conflict_response("Для скасованого бронювання попередню пару не показують")

        previous = get_previous_booking(booking)
        if previous is None:
            result = {"previous_lesson": None, "message": NO_PREVIOUS_LESSON_MESSAGE}
        else:
            lesson = previous.lesson
            result = {
                "previous_lesson": {
                    "subject": lesson.subject,
                    "group": lesson.group.name,
                    "teacher": str(lesson.teacher),
                    "start_time": previous.start_time,
                    "end_time": previous.end_time,
                },
                "message": None,
            }
        return Response(PreviousLessonResponseSerializer(result).data, status=status.HTTP_200_OK)


class BookingChangeRoomAPIView(APIView):
    permission_classes = [IsTeacherOrDispatcher]

    @extend_schema(
        summary="Змінити аудиторію бронювання",
        description="Переносить заняття в іншу аудиторію, пише запис в аудит і сповіщає групу.",
        request=BookingChangeRoomSerializer,
        responses={
            200: BookingResponseSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def post(self, request, pk, format=None):
        booking = Booking.objects.select_related("lesson__group", "room").filter(pk=pk).first()
        if booking is None:
            return not_found_response("Бронювання", pk)

        if not can_manage_lesson(request.user, booking.lesson):
            return forbidden_response("Викладач може змінювати аудиторію лише власних занять")

        serializer = BookingChangeRoomSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        if booking.status != Booking.BookingStatus.ACTIVE:
            return conflict_response("Скасоване бронювання змінити не можна")

        new_room = Room.objects.filter(pk=serializer.validated_data["room_id"]).first()
        if new_room is None:
            return unknown_reference_response("room_id", "Аудиторію")

        if new_room.pk == booking.room_id:
            errors = {"room_id": ["Заняття вже призначене в цій аудиторії."]}
            return Response(get_validation_error_response(errors), status=status.HTTP_400_BAD_REQUEST)

        if not new_room.is_available:
            return conflict_response("Аудиторія недоступна для використання")

        try:
            booking = bookings.change_booking_room(booking, new_room, serializer.validated_data["reason"], request.user)
            return Response(BookingResponseSerializer(booking).data, status=status.HTTP_200_OK)
        except bookings.BookingConflictError as e:
            return conflict_response(str(e))


class UserBookingsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Бронювання поточного користувача",
        parameters=[UserBookingsQuerySerializer],
        responses={200: BookingResponseSerializer(many=True), 400: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = UserBookingsQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)

        user_bookings = Booking.objects.filter(user=request.user).order_by("-start_time")
        limit = query.validated_data.get("limit", 10)
        user_bookings = user_bookings[:limit]

        serializer = BookingResponseSerializer(user_bookings, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


# ==========================================
# API Розкладу (Schedule)
# ==========================================


class AcademicGroupListAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Список академічних груп",
        description="Повертає перелік усіх академічних груп",
        responses={200: AcademicGroupSerializer(many=True), 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        groups = AcademicGroup.objects.all()
        return Response(AcademicGroupSerializer(groups, many=True).data, status=status.HTTP_200_OK)


class ScheduleAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Розклад занять",
        description=(
            "Студент бачить розклад своєї групи, викладач - власні заняття, диспетчер - будь-які "
            "(з можливістю відфільтрувати за групою). Тільки для читання."
        ),
        parameters=[ScheduleQuerySerializer],
        responses={200: ScheduleItemSerializer(many=True), 400: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = ScheduleQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)

        room_changes = AuditLog.objects.filter(action="room_changed")
        active_bookings = (
            Booking.objects.filter(status=Booking.BookingStatus.ACTIVE)
            .select_related("room")
            .prefetch_related(Prefetch("audit_logs", queryset=room_changes, to_attr="room_changes"))
        )
        lessons = Lesson.objects.select_related("group", "teacher").prefetch_related(
            Prefetch("bookings", queryset=active_bookings, to_attr="active_bookings")
        )
        lessons = schedule.limit_lessons_to_user(lessons, request.user, query.validated_data.get("group_id"))

        date_from = query.validated_data.get("date_from")
        if date_from:
            lessons = lessons.filter(date__gte=date_from)

        date_to = query.validated_data.get("date_to")
        if date_to:
            lessons = lessons.filter(date__lte=date_to)

        offset = query.validated_data["offset"]
        limit = query.validated_data["limit"]
        lessons = lessons[offset : offset + limit]

        serializer = ScheduleItemSerializer([schedule.build_schedule_item(lesson) for lesson in lessons], many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


# ==========================================
# API Аудит-логу (AuditLog, FR-017)
# ==========================================


class AuditLogListAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Історія змін бронювань (аудит-лог)",
        description=(
            "Диспетчер переглядає записи про перенесення й скасування бронювань: час, автор, "
            "попередня та нова аудиторії, причина. Найновіші записи першими. Тільки для читання: "
            "редагувати чи видаляти записи через API неможливо."
        ),
        parameters=[AuditLogQuerySerializer],
        responses={200: AuditLogEntrySerializer(many=True), 400: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = AuditLogQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)
        params = query.validated_data

        logs = AuditLog.objects.select_related("user", "previous_room", "new_room", "booking__lesson")

        if "booking_id" in params:
            logs = logs.filter(booking_id=params["booking_id"])
        if "room_id" in params:
            logs = logs.filter(Q(previous_room_id=params["room_id"]) | Q(new_room_id=params["room_id"]))
        if "action" in params:
            logs = logs.filter(action=params["action"])
        if "date_from" in params:
            logs = logs.filter(created_at__date__gte=params["date_from"])
        if "date_to" in params:
            logs = logs.filter(created_at__date__lte=params["date_to"])

        offset = params["offset"]
        logs = logs.order_by("-created_at", "-id")[offset : offset + params["limit"]]
        return Response(AuditLogEntrySerializer(logs, many=True).data, status=status.HTTP_200_OK)


# ==========================================
# API Користувачів (FR-003)
# ==========================================


class UserListAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Перелік користувачів і їхніх ролей",
        description=(
            "Диспетчер переглядає облікові записи з ролями (FR-003). Фільтри: роль і пошук за частиною "
            "email або імені. Сортування за email."
        ),
        parameters=[UserListQuerySerializer],
        responses={200: ManagedUserSerializer(many=True), 400: ErrorResponseSerializer, 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = UserListQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)
        params = query.validated_data

        found = User.objects.all()
        if "role" in params:
            found = found.filter(role=params["role"])
        search = params.get("search", "")
        if search:
            found = found.filter(Q(email__icontains=search) | Q(full_name__icontains=search))

        offset = params["offset"]
        found = found.order_by("email", "id")[offset : offset + params["limit"]]
        return Response(ManagedUserSerializer(found, many=True).data, status=status.HTTP_200_OK)


class UserRoleAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Змінити роль користувача",
        description=(
            "Диспетчер призначає користувачу одну з ролей: student, teacher, dispatcher (FR-003). Нова роль діє "
            "з наступного запиту користувача. Власну роль змінити не можна (409). Повторне призначення "
            "поточної ролі нічого не змінює."
        ),
        request=UserRoleUpdateSerializer,
        responses={
            200: ManagedUserSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def patch(self, request, pk, format=None):
        target = User.objects.filter(pk=pk).first()
        if target is None:
            return not_found_response("Користувача", pk)

        serializer = UserRoleUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        try:
            user_service.change_user_role(request.user, target, serializer.validated_data["role"])
        except user_service.SelfRoleChangeError as error:
            return conflict_response(str(error))

        return Response(ManagedUserSerializer(target).data, status=status.HTTP_200_OK)


# ==========================================
# API Конфліктів імпорту (US-09, FR-013, FR-014)
# ==========================================

NO_CONFLICTS_MESSAGE = "Конфліктів не виявлено"


def _conflicts_queryset():
    active = Booking.objects.filter(status=Booking.BookingStatus.ACTIVE).select_related("room")
    return Conflict.objects.select_related(
        "room", "first_lesson__group", "first_lesson__teacher", "second_lesson__group", "second_lesson__teacher"
    ).prefetch_related(
        Prefetch("first_lesson__bookings", queryset=active, to_attr="active_bookings"),
        Prefetch("second_lesson__bookings", queryset=active, to_attr="active_bookings"),
    )


def _conflict_lesson_payload(lesson):
    booking = lesson.active_bookings[0] if lesson.active_bookings else None
    return {
        "id": lesson.id,
        "subject": lesson.subject,
        "group": lesson.group.name,
        "teacher": lesson.teacher.full_name if lesson.teacher else None,
        "date": lesson.date,
        "start_time": lesson.start_time,
        "end_time": lesson.end_time,
        "booking_id": booking.id if booking else None,
        "room": booking.room if booking else None,
    }


def _conflict_payload(conflict):
    return {
        "id": conflict.id,
        "status": conflict.status,
        "room": conflict.room,
        "overlap_start": conflict.overlap_start,
        "overlap_end": conflict.overlap_end,
        "detected_at": conflict.detected_at,
        "resolved_at": conflict.resolved_at,
        "first_lesson": _conflict_lesson_payload(conflict.first_lesson),
        "second_lesson": _conflict_lesson_payload(conflict.second_lesson),
    }


class ConflictListAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Конфлікти аудиторій після імпорту із САЗ",
        description=(
            "Звіт для диспетчера (US-09, FR-013): накладки, виявлені під час імпорту розкладу, - аудиторія, час "
            "перетину, обидва заняття з групою й викладачем і їхні поточні аудиторії. Найближчі першими. "
            "Якщо конфліктів немає, message містить «Конфліктів не виявлено»."
        ),
        parameters=[ConflictQuerySerializer],
        responses={200: ConflictListResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = ConflictQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)
        params = query.validated_data

        items = _conflicts_queryset()
        if params["status"] != "all":
            items = items.filter(status=params["status"])
        offset = params["offset"]
        items = items.order_by("overlap_start", "id")[offset : offset + params["limit"]]

        payload = [_conflict_payload(conflict) for conflict in items]
        data = {"conflicts": payload, "message": None if payload else NO_CONFLICTS_MESSAGE}
        return Response(ConflictListResponseSerializer(data).data, status=status.HTTP_200_OK)


class ConflictAlternativesAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Підібрати аудиторію для розв'язання конфлікту",
        description=(
            "FR-014: вільні аудиторії для одного із занять конфлікту (lesson_id) за тими самими правилами, що й "
            "FR-010: доступні, не менші за місткість аудиторії конфлікту, без активних бронювань на час заняття. "
            "Саму аудиторію конфлікту не пропонують - вона лишається другому заняттю. Початковий пошук - у корпусі "
            "аудиторії конфлікту; expand=true розширює його на інші корпуси."
        ),
        parameters=[ConflictAlternativesQuerySerializer],
        responses={
            200: RoomAlternativesResponseSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def get(self, request, pk, format=None):
        conflict = Conflict.objects.select_related("room", "first_lesson", "second_lesson").filter(pk=pk).first()
        if conflict is None:
            return not_found_response("Конфлікт", pk)

        query = ConflictAlternativesQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)
        params = query.validated_data

        if conflict.status == Conflict.ConflictStatus.RESOLVED:
            return conflict_response("Конфлікт уже вирішено")
        lessons = {conflict.first_lesson_id: conflict.first_lesson, conflict.second_lesson_id: conflict.second_lesson}
        lesson = lessons.get(params["lesson_id"])
        if lesson is None:
            errors = {"lesson_id": ["Заняття не належить до цього конфлікту"]}
            return Response(get_validation_error_response(errors), status=status.HTTP_400_BAD_REQUEST)

        building = params.get("building", conflict.room.building)
        expanded = params["expand"]
        candidates = Room.objects.all() if expanded else Room.objects.filter(building=building)
        rooms = suggest_rooms(
            candidates,
            min_capacity=params.get("min_capacity", conflict.room.capacity),
            busy_room_ids=conflicts.busy_room_ids(conflict, lesson),
            preferred_building=building,
        )

        message = None
        if not rooms and expanded:
            message = "Вільних аудиторій потрібної місткості немає в жодному корпусі."
        elif not rooms:
            message = f"У корпусі {building} немає вільних аудиторій потрібної місткості. Спробуйте інші корпуси."

        result = {"building": building, "expanded": expanded, "rooms": rooms, "message": message}
        return Response(RoomAlternativesResponseSerializer(result).data, status=status.HTTP_200_OK)


class ConflictResolveAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Розв'язати конфлікт аудиторій",
        description=(
            "FR-014: диспетчер призначає одному із занять конфлікту іншу аудиторію. Друге заняття, яке через "
            "конфлікт лишилося без бронювання, отримує звільнену аудиторію, а конфлікт стає вирішеним. "
            "Перед збереженням перевіряється, що нові призначення не створюють накладок (інакше 409). "
            "Предмет, група й час занять не змінюються; перенесення записується в аудит-лог."
        ),
        request=ConflictResolveSerializer,
        responses={
            200: ConflictSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def post(self, request, pk, format=None):
        conflict = _conflicts_queryset().filter(pk=pk).first()
        if conflict is None:
            return not_found_response("Конфлікт", pk)

        serializer = ConflictResolveSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)
        params = serializer.validated_data

        lesson = Lesson.objects.filter(pk=params["lesson_id"]).first()
        if lesson is None:
            return unknown_reference_response("lesson_id", "Заняття")
        new_room = Room.objects.filter(pk=params["room_id"]).first()
        if new_room is None:
            return unknown_reference_response("room_id", "Аудиторію")
        if not new_room.is_available:
            return conflict_response("Аудиторія недоступна для використання")

        try:
            conflicts.resolve(conflict, lesson, new_room, params["reason"], request.user)
        except conflicts.ConflictResolutionError as error:
            if error.field is None:
                return conflict_response(str(error))
            errors = {error.field: [str(error)]}
            return Response(get_validation_error_response(errors), status=status.HTTP_400_BAD_REQUEST)
        except conflicts.ConflictRoomStillBusyError as error:
            return conflict_response(str(error))

        resolved = _conflicts_queryset().get(pk=pk)
        return Response(ConflictSerializer(_conflict_payload(resolved)).data, status=status.HTTP_200_OK)


# ==========================================
# API Синхронізації (Sync)
# ==========================================


class SyncLogListAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Отримати історію синхронізацій",
        description="Повертає список логів імпорту розкладу із САЗ.",
        responses={200: SyncLogSerializer(many=True)},
    )
    def get(self, request, format=None):
        logs = SyncLog.objects.all().order_by("-started_at")
        serializer = SyncLogSerializer(logs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class SyncTriggerAPIView(APIView):
    permission_classes = [IsDispatcher]

    @extend_schema(
        summary="Імпортувати розклад із САЗ",
        description=(
            "Ручна синхронізація (FR-004, FR-005). САЗ показує розклад лише після входу, тому диспетчер "
            "завантажує збережену HTML-сторінку попереднього перегляду розкладу "
            "(multipart/form-data: file, semester_start). Кожна спроба пишеться в журнал синхронізації; "
            "якщо сторінку не вдалося розібрати, статус failed, а раніше імпортовані дані не змінюються (REL-002). "
            "Повторний імпорт того самого розкладу не дублює даних."
        ),
        request={"multipart/form-data": SazImportRequestSerializer},
        responses={201: SyncResultSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer},
    )
    def post(self, request, format=None):
        form = SazImportRequestSerializer(data=request.data)
        if not form.is_valid():
            return Response(get_validation_error_response(form.errors), status=status.HTTP_400_BAD_REQUEST)

        # Тип файлу (HTML-сторінка САЗ чи .docx факультету) визначає парсер за вмістом, тож передаємо байти.
        content = form.validated_data["file"].read()
        log, result = saz_import.run_sync(content, form.validated_data["semester_start"])
        data = {
            "id": log.id,
            "started_at": log.started_at,
            "finished_at": log.finished_at,
            "status": log.status,
            "trigger": log.trigger,
            "error_message": log.error_message or None,
            "summary": result.as_dict() if result else None,
        }
        return Response(SyncResultSerializer(data).data, status=status.HTTP_201_CREATED)


# ==========================================
# API Системи (System Health)
# ==========================================


HEALTH_CHECK_DB_TIMEOUT_MS = "2000"


class HealthCheckResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    dependency = serializers.CharField(required=False)


class HealthCheckAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Перевірка здоров'я сервісу",
        responses={200: HealthCheckResponseSerializer, 503: HealthCheckResponseSerializer},
    )
    def get(self, request, format=None):
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true), 1;", [HEALTH_CHECK_DB_TIMEOUT_MS])
                cursor.fetchone()
            return Response({"status": "healthy"}, status=status.HTTP_200_OK)
        except DatabaseError:
            return Response(
                {"status": "unhealthy", "dependency": "database"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


# ==========================================
# API Моїх дисциплін (StudentDiscipline)
# ==========================================


def _normalize_subject(raw_subject):
    """Прибирає хвіст у дужках на кшталт '(лекція)', якщо він є в назві."""
    text = (raw_subject or "").strip()
    if text.endswith(")"):
        idx = text.rfind("(")
        if idx != -1:
            return text[:idx].strip()
    return text


def _get_groups_by_subject():
    """Повертає словник {назва_дисципліни: [AcademicGroup, ...]} з усіх наявних занять."""
    pairs = Lesson.objects.select_related("group").values_list("subject", "group_id", "group__name").distinct()
    subject_groups = {}
    for raw_subject, group_id, group_name in pairs:
        base_subject = _normalize_subject(raw_subject)
        if not base_subject:
            continue
        bucket = subject_groups.setdefault(base_subject, {})
        bucket[group_id] = {"id": group_id, "name": group_name}

    result = {}
    for subj, groups_map in subject_groups.items():
        all_groups = sorted(groups_map.values(), key=lambda g: g["name"])
        practice_groups = [g for g in all_groups if "лекційний потік" not in g["name"].lower()]
        result[subj] = practice_groups or all_groups
    return result


def _filter_groups_for_student(groups, user):
    """Залишає лише групи спеціальності й курсу студента, якщо вони є для цієї дисципліни."""
    if not user.group_id:
        return groups

    specialty_course = schedule.extract_specialty_course(user.group.name)
    if not specialty_course:
        return groups

    prefix = specialty_course.lower()
    matching_groups = [group for group in groups if group["name"].lower().startswith(prefix)]
    return matching_groups or groups


def _seed_mandatory_disciplines(user):
    """Якщо у студента ще порожній список, додає предмети його спеціальності й курсу."""
    if not user.group_id or StudentDiscipline.objects.filter(user=user).exists():
        return

    specialty_course = schedule.extract_specialty_course(user.group.name)
    if not specialty_course:
        return

    existing_subjects = set(StudentDiscipline.objects.filter(user=user).values_list("subject", flat=True))

    course_lessons = (
        Lesson.objects.filter(group__name__istartswith=specialty_course)
        .select_related("group")
        .values_list("subject", "group_id", "group__name")
        .distinct()
    )

    subject_to_group_id = {}
    for raw_subject, group_id, group_name in course_lessons:
        base_subject = _normalize_subject(raw_subject)
        if not base_subject or base_subject in existing_subjects:
            continue
        is_lecture = "лекційний потік" in group_name.lower()
        if group_id == user.group_id:
            subject_to_group_id[base_subject] = group_id
        elif base_subject not in subject_to_group_id:
            subject_to_group_id[base_subject] = group_id
        elif not is_lecture and subject_to_group_id[base_subject] != user.group_id:
            subject_to_group_id[base_subject] = group_id

    if subject_to_group_id:
        StudentDiscipline.objects.bulk_create(
            [
                StudentDiscipline(user=user, subject=subject, group_id=group_id)
                for subject, group_id in subject_to_group_id.items()
            ],
            ignore_conflicts=True,
        )


class AvailableDisciplinesAPIView(APIView):
    permission_classes = [IsStudent]

    @extend_schema(
        summary="Пошук доступних дисциплін та їхніх груп",
        responses={200: AvailableDisciplineSerializer(many=True), 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query_text = (request.query_params.get("q") or "").strip().lower()
        groups_by_subject = _get_groups_by_subject()

        items = [
            {"subject": subj, "groups": groups}
            for subj, groups in sorted(groups_by_subject.items())
            if not query_text or query_text in subj.lower()
        ]
        return Response(AvailableDisciplineSerializer(items, many=True).data, status=status.HTTP_200_OK)


class StudentDisciplineListCreateAPIView(APIView):
    permission_classes = [IsStudent]

    @extend_schema(
        summary="Список обраних дисциплін студента",
        responses={200: StudentDisciplineSerializer(many=True), 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        _seed_mandatory_disciplines(request.user)
        groups_by_subject = _get_groups_by_subject()
        records = StudentDiscipline.objects.filter(user=request.user).select_related("group")
        payload = [
            {
                "id": rec.id,
                "subject": rec.subject,
                "group": rec.group,
                "available_groups": _filter_groups_for_student(
                    groups_by_subject.get(rec.subject, [{"id": rec.group_id, "name": rec.group.name}]),
                    request.user,
                ),
            }
            for rec in records
        ]
        return Response(StudentDisciplineSerializer(payload, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Додати дисципліну до списку студента",
        request=StudentDisciplineCreateSerializer,
        responses={
            201: StudentDisciplineSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            409: ErrorResponseSerializer,
        },
    )
    def post(self, request, format=None):
        serializer = StudentDisciplineCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        subject = _normalize_subject(serializer.validated_data["subject"])
        group = AcademicGroup.objects.filter(pk=serializer.validated_data["group_id"]).first()
        if group is None:
            return unknown_reference_response("group_id", "Академічну групу")

        if StudentDiscipline.objects.filter(user=request.user, subject=subject).exists():
            return conflict_response("Ця дисципліна вже додана до вашого списку")

        record = StudentDiscipline.objects.create(user=request.user, subject=subject, group=group)
        groups_by_subject = _get_groups_by_subject()
        payload = {
            "id": record.id,
            "subject": record.subject,
            "group": record.group,
            "available_groups": _filter_groups_for_student(
                groups_by_subject.get(subject, [{"id": group.id, "name": group.name}]),
                request.user,
            ),
        }
        return Response(StudentDisciplineSerializer(payload).data, status=status.HTTP_201_CREATED)


class StudentDisciplineDetailAPIView(APIView):
    permission_classes = [IsStudent]

    @extend_schema(
        summary="Змінити групу для обраної дисципліни",
        request=StudentDisciplineUpdateSerializer,
        responses={
            200: StudentDisciplineSerializer,
            400: ErrorResponseSerializer,
            403: ErrorResponseSerializer,
            404: ErrorResponseSerializer,
        },
    )
    def patch(self, request, pk, format=None):
        record = StudentDiscipline.objects.select_related("group").filter(pk=pk, user=request.user).first()
        if record is None:
            return not_found_response("Дисципліну", pk)

        serializer = StudentDisciplineUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(get_validation_error_response(serializer.errors), status=status.HTTP_400_BAD_REQUEST)

        group = AcademicGroup.objects.filter(pk=serializer.validated_data["group_id"]).first()
        if group is None:
            return unknown_reference_response("group_id", "Академічну групу")

        record.group = group
        record.save(update_fields=["group"])

        groups_by_subject = _get_groups_by_subject()
        payload = {
            "id": record.id,
            "subject": record.subject,
            "group": record.group,
            "available_groups": _filter_groups_for_student(
                groups_by_subject.get(record.subject, [{"id": group.id, "name": group.name}]),
                request.user,
            ),
        }
        return Response(StudentDisciplineSerializer(payload).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Видалити дисципліну зі списку студента",
        responses={204: None, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer},
    )
    def delete(self, request, pk, format=None):
        record = StudentDiscipline.objects.filter(pk=pk, user=request.user).first()
        if record is None:
            return not_found_response("Дисципліну", pk)

        record.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
