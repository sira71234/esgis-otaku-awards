import secrets

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Email-first user manager with role-aware staff/superuser flags."""

    use_in_migrations = True

    def _create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Une adresse e-mail est obligatoire.")
        email = self.normalize_email(email).strip().lower()
        role = extra_fields.setdefault("role", User.Role.VOTER)
        if role == User.Role.SUPER_ADMIN:
            extra_fields["is_staff"] = True
            extra_fields["is_superuser"] = True
        elif role == User.Role.ADMIN:
            extra_fields["is_staff"] = True
            extra_fields["is_superuser"] = False
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.VOTER)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields["role"] = User.Role.SUPER_ADMIN
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        VOTER = "voter", "Votant"
        ADMIN = "admin", "Admin"
        SUPER_ADMIN = "super_admin", "Super admin"

    username = None
    first_name = None
    last_name = None

    email = models.EmailField("adresse e-mail", unique=True)
    display_name = models.CharField("nom affiché", max_length=120, blank=True)
    role = models.CharField("rôle", max_length=20, choices=Role.choices, default=Role.VOTER)
    is_internal = models.BooleanField(
        "profil interne",
        default=False,
        help_text="Attribué automatiquement via le lien du club, ou corrigé par un super admin.",
    )
    avatar_url = models.URLField("photo de profil", max_length=500, blank=True)
    is_blocked = models.BooleanField("compte bloqué", default=False)
    created_at = models.DateTimeField("inscrit le", default=timezone.now, db_index=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "compte"
        verbose_name_plural = "comptes"

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        if not self.display_name:
            self.display_name = self.email.split("@")[0] if self.email else "Membre"
        # Keep Django's permission flags aligned with the business role.
        if self.role == self.Role.SUPER_ADMIN:
            self.is_staff = True
            self.is_superuser = True
        elif self.role == self.Role.ADMIN:
            self.is_staff = True
            self.is_superuser = False
        else:
            self.is_staff = False
            self.is_superuser = False
        super().save(*args, **kwargs)

    # ----- Business helpers -------------------------------------------------
    @property
    def is_voter(self):
        return self.role == self.Role.VOTER

    @property
    def is_admin_role(self):
        return self.role in {self.Role.ADMIN, self.Role.SUPER_ADMIN} and not self.is_blocked and self.is_active

    @property
    def is_super_admin_role(self):
        return self.role == self.Role.SUPER_ADMIN and not self.is_blocked and self.is_active

    @property
    def initials(self):
        source = self.display_name or self.email or "?"
        parts = [p for p in source.replace("-", " ").split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    @property
    def short_name(self):
        source = self.display_name or self.email
        return source.split()[0] if source else "Membre"

    @property
    def profile_label(self):
        if self.role == self.Role.SUPER_ADMIN:
            return "Super admin"
        if self.role == self.Role.ADMIN:
            return "Admin"
        return "Interne" if self.is_internal else "Externe"

    def get_full_name(self):
        return self.display_name

    def get_short_name(self):
        return self.short_name

    def __str__(self):
        return f"{self.display_name} <{self.email}>"


def generate_invite_code():
    return secrets.token_urlsafe(18)


class ClubInvite(models.Model):
    """Secret club link. Visiting it grants (or upgrades to) the internal profile."""

    code = models.CharField("code secret", max_length=80, unique=True, default=generate_invite_code)
    label = models.CharField("libellé", max_length=120, default="Lien officiel du club")
    is_active = models.BooleanField("actif", default=True)
    created_at = models.DateTimeField("créé le", default=timezone.now)
    created_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_invites",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "lien club"
        verbose_name_plural = "liens club"

    @classmethod
    def active(cls):
        return cls.objects.filter(is_active=True).order_by("-created_at", "-id").first()

    def __str__(self):
        return f"{self.label} ({self.code[:6]}…)"
