from django.shortcuts import render
from django.views.decorators.http import require_GET


@require_GET
def login_view(request):
    request.session.pop("has_seen_welcome", None)
    return render(request, "login.html")


@require_GET
def home_view(request):
    # Перевіряємо сесію для показу привітання
    show_welcome = not request.session.get("has_seen_welcome", False)

    if show_welcome:
        request.session["has_seen_welcome"] = True

    context = {
        "show_welcome": show_welcome,
    }
    return render(request, "home.html", context)


@require_GET
def bookings_view(request):
    """Мої бронювання: зміна аудиторії та скасування (викладач, диспетчер). Дані завантажує bookings.js."""
    return render(request, "bookings.html")


@require_GET
def saz_import_view(request):
    """Імпорт розкладу із САЗ (диспетчер). Дані надсилає й показує saz_import.js."""
    return render(request, "saz_import.html")


@require_GET
def conflicts_view(request):
    """Конфлікти аудиторій після імпорту із САЗ (диспетчер, US-09, FR-014). Дані завантажує conflicts.js."""
    return render(request, "conflicts.html")


@require_GET
def schedule_view(request):
    """Розклад занять за роллю користувача (студент, викладач, диспетчер). Дані завантажує schedule.js."""
    return render(request, "schedule.html")


@require_GET
def my_disciplines(request):
    """Сторінка налаштування дисциплін та практичних груп студента."""
    return render(request, "my_disciplines.html")


@require_GET
def audit_log_view(request):
    """Журнал аудиту бронювань (диспетчер). Дані завантажує audit_log.js із GET /api/v1/audit-logs/."""
    return render(request, "audit_log.html")


@require_GET
def rooms_view(request):
    """Довідник аудиторій (FR-008, FR-009, FR-018). Дані завантажує rooms.js із GET /api/v1/rooms/."""
    return render(request, "rooms.html")


@require_GET
def notifications_view(request):
    """Мої сповіщення (усі ролі, FR-015, FR-016). Дані завантажує notifications.js."""
    return render(request, "notifications.html")


@require_GET
def users_view(request):
    """Користувачі й ролі (диспетчер, FR-003). Дані завантажує users.js із GET /api/v1/users/."""
    return render(request, "users.html")
