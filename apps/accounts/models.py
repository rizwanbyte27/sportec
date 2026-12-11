"""
Admin accounts for Sportec (ADR 0004).

Only admins log in; visitors are anonymous. Two roles:
- COLLEGE_ADMIN: manages everything.
- SPORT_ADMIN: manages only the events assigned to them (EventAssignment).

Only College Admins may be staff or superusers (DB constraint), so the Django
admin site stays a College Admin tool (API_SPEC 5.6). Permission checks live in
apps.accounts.permissions.
"""

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


class Role(models.TextChoices):
    COLLEGE_ADMIN = "COLLEGE_ADMIN", "College Admin"
    SPORT_ADMIN = "SPORT_ADMIN", "Sport Admin"


class UserManager(BaseUserManager["User"]):
    """Creates users with email as the login identifier (there is no username)."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields) -> User:
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)  # stores a salted hash, never the password itself
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields) -> User:
        extra_fields.setdefault("role", Role.SPORT_ADMIN)
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields) -> User:
        extra_fields.setdefault("role", Role.COLLEGE_ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["role"] != Role.COLLEGE_ADMIN:
            raise ValueError("A superuser must be a College Admin.")
        if not (extra_fields["is_staff"] and extra_fields["is_superuser"]):
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, username: str) -> User:
        """Called at login: match the email case-insensitively ("Ravi@X.com" == "ravi@x.com")."""
        return self.get(email__iexact=username)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=120)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SPORT_ADMIN)
    is_active = models.BooleanField(
        default=True, help_text="Untick instead of deleting, so match history keeps its author."
    )
    is_staff = models.BooleanField(
        default=False, help_text="Can log in to the Django admin site (College Admins only)."
    )
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"  # what people type to log in
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]  # asked by `createsuperuser`, besides email and password

    class Meta:
        ordering = ["full_name"]
        constraints = [
            # Defence in depth: even if code forgets to lower-case, the DB rejects
            # "Ravi@x.com" when "ravi@x.com" exists.
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values), name="accounts_user_role_valid"
            ),
            # The Django admin is not filtered per event, so a Sport Admin must never
            # reach it: staff and superuser flags are College Admin only.
            models.CheckConstraint(
                condition=models.Q(role=Role.COLLEGE_ADMIN)
                | models.Q(is_staff=False, is_superuser=False),
                name="accounts_user_staff_is_college_admin",
                violation_error_message="Only College Admins can have staff or superuser access.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}>"

    @property
    def is_college_admin(self) -> bool:
        return self.role == Role.COLLEGE_ADMIN


class EventAssignment(models.Model):
    """A Sport Admin manages this event (FR-12). Only College Admins create these (FR-13)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="event_assignments")
    event = models.ForeignKey("meet.Event", on_delete=models.CASCADE, related_name="assignments")

    class Meta:
        ordering = ["user", "event"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "event"], name="accounts_eventassignment_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.full_name} manages {self.event}"


class LoginFailure(models.Model):
    """
    One failed login (P7-01). Counted per email and per IP over a short window to
    refuse password guessing. Kept in the database, not in memory, because every
    request on Vercel may land on a different serverless instance.
    """

    email = models.CharField(max_length=254, blank=True)  # as typed, normalised; may not exist
    ip = models.CharField(max_length=64)  # from the trusted header, else the connection
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["email", "created_at"], name="accounts_loginfail_email"),
            models.Index(fields=["ip", "created_at"], name="accounts_loginfail_ip"),
        ]

    def __str__(self) -> str:
        return f"{self.email or '(no email)'} from {self.ip} at {self.created_at:%Y-%m-%d %H:%M}"
