"""Django admin site configuration for User and event assignments (College Admin only)."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

from .models import EventAssignment, LoginFailure, User


class UserCreationAdminForm(AdminUserCreationForm):
    class Meta:
        model = User
        fields = ("email", "full_name", "role")


class UserChangeAdminForm(UserChangeForm):
    class Meta:
        model = User
        fields = ("email", "full_name", "role", "is_active", "is_staff")


class EventAssignmentInline(admin.TabularInline):
    """FR-13: the College Admin assigns events to a Sport Admin on the user's page."""

    model = EventAssignment
    extra = 0
    verbose_name = "managed event"
    verbose_name_plural = "Managed events (Sport Admins only; College Admins manage all)"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Django's built-in UserAdmin expects a `username` field; these settings
    # replace every reference to it with our fields.
    form = UserChangeAdminForm
    add_form = UserCreationAdminForm

    list_display = ("email", "full_name", "role", "is_active", "last_login")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("email", "full_name")
    ordering = ("full_name",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("full_name", "role")}),
        ("Access", {"fields": ("is_active", "is_staff", "is_superuser")}),
        ("History", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "role", "password1", "password2"),
            },
        ),
    )
    readonly_fields = ("last_login", "date_joined")
    inlines = [EventAssignmentInline]

    def has_delete_permission(self, request, obj=None):
        # Deleting a user would blank who entered a result or changed a locked roster
        # (BR-16, BR-21). Untick "active" instead: it ends their access at once (P7-03).
        return False


@admin.register(LoginFailure)
class LoginFailureAdmin(admin.ModelAdmin):
    """
    The way out of a login lock (P7-03; docs/runbooks/login-lock.md): a signed-in College
    Admin deletes the failures for a locked email or address, and it can sign in at once.
    """

    list_display = ("email", "ip", "created_at")
    search_fields = ("email", "ip")
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
