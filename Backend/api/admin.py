"""
Налаштування Django-адмінки UniSpace для диспетчера.

Примітка щодо використання ШІ: цей модуль написано за допомогою ШІ (Claude)
Код перевірено людиною(Тимохина Ксенія).
"""

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db.models import Q
from django.utils import timezone

from .models import (
    AcademicGroup,
    AuditLog,
    Booking,
    Conflict,
    Lesson,
    Notification,
    Room,
    SyncLog,
    User,
    StudentDiscipline,
    SazTeacherLink,
)
from .services.saz_teacher_links import link_saz_teacher, validate_teacher_link

# ==========================================
# Inline-блоки
# ==========================================


class BookingInline(admin.TabularInline):
    """Бронювання заняття: лише перегляд, бо час береться із заняття, а накладки контролює БД."""

    model = Booking
    fields = ("room", "status", "source", "start_time", "end_time")
    readonly_fields = ("room", "status", "source", "start_time", "end_time")
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


class AuditLogInline(admin.TabularInline):
    """Історія дій над бронюванням. Журнал незмінний, тому лише перегляд."""

    model = AuditLog
    fields = ("created_at", "user", "action", "previous_room", "new_room", "reason")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ReadOnlyAdmin(admin.ModelAdmin):
    """Лише перегляд: записи створює система (сервіс чи парсер), вручну їх не додають, не змінюють і не видаляють."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================
# Користувачі та групи
# ==========================================


@admin.register(AcademicGroup)
class AcademicGroupAdmin(admin.ModelAdmin):
    """
    Реєструємо першим, бо на нього посилаються autocomplete_fields у UserAdmin і LessonAdmin.

    Групи приходять із САЗу, а source_key - ключ синхронізації (унікальний, обов'язковий). Диспетчер бачить
    його, але не змінює і не вигадує вручну: інакше наступний імпорт створить дублі або впаде на unique.
    Тому ручне створення груп вимкнено; групи створює лише парсер.
    """

    list_display = ("name", "source_key")
    search_fields = ("name", "source_key")
    readonly_fields = ("source_key",)

    def has_add_permission(self, request):
        return False


class DispatcherCreationForm(forms.ModelForm):
    """Форма додавання користувача/диспетчера без пароля (для Microsoft SSO)."""

    class Meta:
        model = User
        # Прибрано is_staff та is_superuser з форми створення:
        # is_staff виставляється автоматично за роллю, а суперюзерів створюють через CLI або промоутять окремо
        fields = ("email", "full_name", "role", "group")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_unusable_password()
        if user.role == User.RoleChoices.DISPATCHER:
            user.is_staff = True
        if commit:
            user.save()
        return user


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    add_form = DispatcherCreationForm
    form = forms.ModelForm

    list_display = ("email", "full_name", "role", "group", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_superuser", "is_active", "group")
    search_fields = ("email", "full_name", "external_identity_id")
    list_select_related = ("group",)
    autocomplete_fields = ("group",)
    ordering = ("email",)
    readonly_fields = ("external_identity_id", "last_login", "date_joined")

    fieldsets = (
        (None, {"fields": ("email",)}),
        ("Персональні дані", {"fields": ("full_name", "role", "group", "external_identity_id")}),
        (
            "Права доступу",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Важливі дати", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "role", "group"),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.extend(["is_staff", "is_superuser", "groups", "user_permissions"])
            # Не даємо диспетчеру змінювати чи деактивувати акаунт суперюзера
            if obj and obj.is_superuser:
                readonly.extend(["email", "role", "is_active"])
        return readonly

    def has_change_permission(self, request, obj=None):
        if obj and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if not request.user.is_superuser:
            queryset = queryset.filter(is_superuser=False)
        super().delete_queryset(request, queryset)

    def save_model(self, request, obj, form, change):
        if not obj.is_superuser:
            obj.is_staff = obj.role == User.RoleChoices.DISPATCHER
        super().save_model(request, obj, form, change)


# ==========================================
# Аудиторії, заняття та бронювання
# ==========================================


class SazTeacherLinkForm(forms.ModelForm):
    """Примітка щодо використання ШІ: форму зіставлення підготовлено за допомогою ШІ."""

    class Meta:
        model = SazTeacherLink
        fields = ("placeholder", "teacher")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("placeholder", "teacher"):
            self.fields[field].label_from_instance = lambda user: f"{user.full_name} — {user.email}"
        self.fields["teacher"].help_text = "Перевірте особу та університетський email. Самого збігу ПІБ недостатньо."

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("placeholder") and cleaned.get("teacher"):
            # POST адмінки вже обгорнутий у transaction.atomic; серіалізуємо перевірку зі збереженням.
            cleaned["placeholder"] = User.objects.select_for_update().get(pk=cleaned["placeholder"].pk)
            cleaned["teacher"] = User.objects.select_for_update(no_key=True).get(pk=cleaned["teacher"].pk)
            validate_teacher_link(cleaned["placeholder"], cleaned["teacher"])
        return cleaned


@admin.register(SazTeacherLink)
class SazTeacherLinkAdmin(admin.ModelAdmin):
    form = SazTeacherLinkForm
    list_display = ("placeholder", "teacher", "created_by", "created_at")
    list_select_related = ("placeholder", "teacher", "created_by")
    search_fields = ("placeholder__full_name", "placeholder__email", "teacher__email")
    readonly_fields = ("created_by", "created_at")

    def has_add_permission(self, request):
        allowed = request.user.is_superuser or request.user.role == User.RoleChoices.DISPATCHER
        return allowed and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "placeholder":
            kwargs["queryset"] = User.objects.filter(
                Q(external_identity_id__isnull=True) | Q(external_identity_id=""),
                role=User.RoleChoices.TEACHER,
                email__endswith="@saz.invalid",
                saz_teacher_link__isnull=True,
            )
        elif db_field.name == "teacher":
            kwargs["queryset"] = (
                User.objects.filter(
                    role=User.RoleChoices.TEACHER,
                    is_active=True,
                )
                .exclude(external_identity_id__isnull=True)
                .exclude(external_identity_id="")
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        link = link_saz_teacher(obj.placeholder, obj.teacher, request.user)
        obj.pk = link.pk
        obj.created_by = link.created_by
        obj.created_at = link.created_at
        obj._state.adding = False


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("number", "building", "capacity", "projector_working", "has_computers", "is_available")
    list_filter = ("building", "is_available", "projector_working", "has_computers")
    search_fields = ("number", "building", "board_type")
    list_editable = ("is_available",)


@admin.register(Lesson)
class LessonAdmin(ReadOnlyAdmin):
    """
    Заняття приходять із САЗу, тому в адмінці лише перегляд.
    Ручне редагування часу розсинхронізувало б Booking.start_time/end_time та зламало б повторний імпорт.
    """

    list_display = ("subject", "date", "start_time", "end_time", "teacher", "group")
    list_filter = ("date", "group")
    search_fields = ("subject", "source_key", "teacher__email", "teacher__full_name", "group__name")
    list_select_related = ("teacher", "group")
    date_hierarchy = "date"
    inlines = [BookingInline]


@admin.register(Booking)
class BookingAdmin(ReadOnlyAdmin):
    """
    Бронювання: в адмінці лише перегляд.

    Зміни бронювань роблять тільки через API (POST /api/v1/bookings/{id}/change/ та скасування), бо:
    1. створення AuditLog і сповіщень живе в сервісному шарі (api/services/bookings.py), а не в Booking.save().
       Зміна через адмінку пройшла б непомітно: група не отримала б сповіщення, а журнал не зафіксував би дію;
    2. накладку активних бронювань однієї аудиторії відхиляє ExclusionConstraint у PostgreSQL (IntegrityError),
       а адмінка цю помилку не перехоплює (500 замість зрозумілої відповіді);
    3. видалення з адмінки було б жорстким і без запису в AuditLog.
    Час початку й кінця Booking.save() бере із заняття.
    """

    list_display = ("get_lesson_title", "room", "get_teacher", "start_time", "end_time", "status", "source")
    list_filter = ("status", "source", "room__building", "start_time")
    search_fields = (
        "lesson__subject",
        "room__number",
        "lesson__teacher__email",
        "lesson__teacher__full_name",
        "lesson__group__name",
    )
    list_select_related = ("lesson", "lesson__teacher", "room")
    autocomplete_fields = ("lesson", "room", "user")
    readonly_fields = ("start_time", "end_time", "created_at", "updated_at")
    date_hierarchy = "start_time"
    inlines = [AuditLogInline]

    @admin.display(description="Заняття", ordering="lesson__subject")
    def get_lesson_title(self, obj):
        return f"{obj.lesson.subject} ({obj.lesson.date})"

    @admin.display(description="Викладач", ordering="lesson__teacher__full_name")
    def get_teacher(self, obj):
        return obj.lesson.teacher


@admin.register(StudentDiscipline)
class StudentDisciplineAdmin(admin.ModelAdmin):
    list_display = ("user", "subject", "group", "created_at")
    list_filter = ("group",)
    search_fields = ("user__email", "user__full_name", "subject", "group__name")
    list_select_related = ("user", "group")
    autocomplete_fields = ("user", "group")


# ==========================================
# Конфлікти та сповіщення
# ==========================================


@admin.register(Conflict)
class ConflictAdmin(admin.ModelAdmin):
    """Конфлікти виявляє лише парсер САЗ; диспетчер може тільки переглядати їх і позначати вирішеними."""

    list_display = ("room", "first_lesson", "second_lesson", "overlap_start", "overlap_end", "status", "detected_at")
    list_filter = ("status", "detected_at", "room__building")
    search_fields = ("room__number", "first_lesson__subject", "second_lesson__subject")
    list_select_related = ("room", "first_lesson", "second_lesson")
    readonly_fields = (
        "first_lesson",
        "second_lesson",
        "room",
        "overlap_start",
        "overlap_end",
        "detected_at",
        "resolved_at",
    )
    date_hierarchy = "detected_at"
    actions = ["mark_resolved"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if obj.status == Conflict.ConflictStatus.RESOLVED and not obj.resolved_at:
            obj.resolved_at = timezone.now()
        elif obj.status == Conflict.ConflictStatus.OPEN:
            obj.resolved_at = None
        super().save_model(request, obj, form, change)

    @admin.action(description="Позначити вибрані конфлікти вирішеними")
    def mark_resolved(self, request, queryset):
        updated = queryset.filter(status=Conflict.ConflictStatus.OPEN).update(
            status=Conflict.ConflictStatus.RESOLVED, resolved_at=timezone.now()
        )
        self.message_user(request, f"Вирішено конфліктів: {updated}.")


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    """Сповіщення формує лише система (зміна аудиторії, конфлікти), тому в адмінці — лише перегляд."""

    list_display = ("user", "type", "is_read", "created_at")
    list_filter = ("is_read", "type", "created_at")
    search_fields = ("user__email", "user__full_name", "type", "message")
    list_select_related = ("user",)
    date_hierarchy = "created_at"


# ==========================================
# Журнали (лише перегляд)
# ==========================================


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    """AuditLog незмінний (AppendOnlyManager): видалення з адмінки викликало б ValidationError."""

    list_display = ("created_at", "action", "user", "booking", "previous_room", "new_room")
    list_filter = ("action", "created_at")
    search_fields = ("user__email", "booking__lesson__subject", "reason")
    list_select_related = ("user", "booking", "booking__lesson", "booking__room", "previous_room", "new_room")
    date_hierarchy = "created_at"


@admin.register(SyncLog)
class SyncLogAdmin(ReadOnlyAdmin):
    list_display = ("started_at", "finished_at", "status", "trigger")
    list_filter = ("status", "trigger", "started_at")
    search_fields = ("error_message",)
    date_hierarchy = "started_at"
