from django.urls import path
from . import notification_views, views

urlpatterns = [
    path("rooms/", views.RoomListAPIView.as_view(), name="room-list"),
    path("rooms/available-slots/", views.AvailableSlotsAPIView.as_view(), name="available-slots"),
    path("rooms/<uuid:pk>/", views.RoomDetailAPIView.as_view(), name="room-detail"),
    path("bookings/", views.BookingListCreateAPIView.as_view(), name="booking-list-create"),
    path("bookings/<uuid:pk>/", views.BookingDetailAPIView.as_view(), name="booking-detail"),
    path("bookings/<uuid:pk>/change/", views.BookingChangeRoomAPIView.as_view(), name="booking-change-room"),
    path("bookings/<uuid:pk>/alternatives/", views.BookingAlternativesAPIView.as_view(), name="booking-alternatives"),
    path("bookings/<uuid:pk>/previous/", views.BookingPreviousLessonAPIView.as_view(), name="booking-previous"),
    path("users/", views.UserListAPIView.as_view(), name="user-list"),
    path("users/<uuid:pk>/", views.UserRoleAPIView.as_view(), name="user-role"),
    path("users/me/bookings/", views.UserBookingsAPIView.as_view(), name="user-bookings"),
    path("schedule/", views.ScheduleAPIView.as_view(), name="schedule"),
    path("audit-logs/", views.AuditLogListAPIView.as_view(), name="audit-log-list"),
    path("conflicts/", views.ConflictListAPIView.as_view(), name="conflict-list"),
    path(
        "conflicts/<uuid:pk>/alternatives/", views.ConflictAlternativesAPIView.as_view(), name="conflict-alternatives"
    ),
    path("conflicts/<uuid:pk>/resolve/", views.ConflictResolveAPIView.as_view(), name="conflict-resolve"),
    path("sync-logs/", views.SyncLogListAPIView.as_view(), name="sync-log-list"),
    path("sync/", views.SyncTriggerAPIView.as_view(), name="sync-trigger"),
    path("health/", views.HealthCheckAPIView.as_view(), name="health-check"),
    path("groups/", views.AcademicGroupListAPIView.as_view(), name="group-list"),
    path("disciplines/available/", views.AvailableDisciplinesAPIView.as_view(), name="available-disciplines"),
    path("my-disciplines/", views.StudentDisciplineListCreateAPIView.as_view(), name="my-disciplines-list"),
    path("my-disciplines/<uuid:pk>/", views.StudentDisciplineDetailAPIView.as_view(), name="my-disciplines-detail"),
    path("notifications/", notification_views.NotificationListAPIView.as_view(), name="notification-list"),
    path(
        "notifications/read-all/", notification_views.NotificationReadAllAPIView.as_view(), name="notification-read-all"
    ),
    path(
        "notifications/<uuid:pk>/read/", notification_views.NotificationReadAPIView.as_view(), name="notification-read"
    ),
]
