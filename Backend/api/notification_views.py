"""
Внутрішні сповіщення користувача у вебзастосунку (FR-015, FR-016).

Сповіщення створюють сервіси: про зміну аудиторії - bookings._notify_group (FR-015), про конфлікт розкладу після
імпорту - conflicts.notify_teachers (FR-016). Цей модуль дає користувачу переглянути адресовані йому сповіщення
й позначити їх прочитаними. Кожен бачить і змінює лише свої сповіщення: чуже сповіщення повертає 404, щоб не
розкривати, що воно існує.

Примітка щодо використання ШІ: модуль згенеровано ШІ (Claude) за FR-015 і FR-016;
поведінку перевіряють тести test_notifications_api.py.
"""

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification
from .serializers import ErrorResponseSerializer
from .views import get_validation_error_response, not_found_response

# ==========================================
# Серіалізатори
# ==========================================


class NotificationQuerySerializer(serializers.Serializer):
    unread = serializers.BooleanField(required=False, default=False, help_text="true - лише непрочитані")
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20, help_text="Кількість сповіщень")
    offset = serializers.IntegerField(min_value=0, default=0, help_text="Зсув")


class NotificationSerializer(serializers.ModelSerializer):
    type = serializers.CharField(
        read_only=True,
        help_text=(
            "room_changed - зміна аудиторії, conflict_detected - конфлікт розкладу, "
            "sync_failed - невдала синхронізація із САЗ (для диспетчера)"
        ),
    )

    class Meta:
        model = Notification
        fields = ["id", "type", "message", "created_at", "is_read"]


class NotificationListResponseSerializer(serializers.Serializer):
    notifications = NotificationSerializer(many=True, help_text="Сповіщення користувача, найновіші першими")
    unread_count = serializers.IntegerField(help_text="Скільки всього непрочитаних сповіщень")


class NotificationReadAllResponseSerializer(serializers.Serializer):
    updated = serializers.IntegerField(help_text="Скільки сповіщень позначено прочитаними")
    unread_count = serializers.IntegerField(help_text="Скільки непрочитаних лишилося (0)")


def _unread(user):
    return Notification.objects.filter(user=user, is_read=False)


# ==========================================
# API сповіщень
# ==========================================


class NotificationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Мої сповіщення",
        description=(
            "Сповіщення поточного користувача (FR-015, FR-016): про зміну аудиторії заняття його групи та про "
            "конфлікти розкладу його занять. Найновіші першими; unread_count - кількість усіх непрочитаних."
        ),
        parameters=[NotificationQuerySerializer],
        responses={200: NotificationListResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer},
    )
    def get(self, request, format=None):
        query = NotificationQuerySerializer(data=request.query_params)
        if not query.is_valid():
            return Response(get_validation_error_response(query.errors), status=status.HTTP_400_BAD_REQUEST)
        params = query.validated_data

        items = _unread(request.user) if params["unread"] else Notification.objects.filter(user=request.user)
        offset = params["offset"]
        items = items.order_by("-created_at", "-id")[offset : offset + params["limit"]]

        data = {"notifications": list(items), "unread_count": _unread(request.user).count()}
        return Response(NotificationListResponseSerializer(data).data, status=status.HTTP_200_OK)


class NotificationReadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Позначити сповіщення прочитаним",
        description="Повторний виклик нічого не змінює. Чуже або неіснуюче сповіщення - 404.",
        request=None,
        responses={200: NotificationSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer},
    )
    def post(self, request, pk, format=None):
        notification = Notification.objects.filter(pk=pk, user=request.user).first()
        if notification is None:
            return not_found_response("Сповіщення", pk)

        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data, status=status.HTTP_200_OK)


class NotificationReadAllAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Позначити всі мої сповіщення прочитаними",
        request=None,
        responses={200: NotificationReadAllResponseSerializer, 403: ErrorResponseSerializer},
    )
    def post(self, request, format=None):
        updated = _unread(request.user).update(is_read=True)
        data = {"updated": updated, "unread_count": 0}
        return Response(NotificationReadAllResponseSerializer(data).data, status=status.HTTP_200_OK)
