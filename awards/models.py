from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


def default_opens_at():
    return datetime(2026, 12, 19, 9, 0, tzinfo=ZoneInfo(settings.TIME_ZONE))


def default_closes_at():
    return datetime(2026, 12, 31, 23, 59, tzinfo=ZoneInfo(settings.TIME_ZONE))


class Edition(models.Model):
    """Singleton holding the schedule and publication state of the edition."""

    class State(models.TextChoices):
        UPCOMING = "upcoming", "Bientôt"
        OPEN = "open", "Vote ouvert"
        CLOSED = "closed", "Vote clôturé"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    title = models.CharField("titre", max_length=120, default="Anime Awards 2026")
    year = models.PositiveSmallIntegerField("année", default=2026)
    club_name = models.CharField("club", max_length=120, default="Club Otaku ESGIS")
    tagline = models.CharField(
        "accroche",
        max_length=240,
        default="Une année de frissons. Une seule soirée pour trancher.",
    )
    opens_at = models.DateTimeField("ouverture du vote", default=default_opens_at)
    closes_at = models.DateTimeField("clôture du vote", default=default_closes_at)
    results_published = models.BooleanField("palmarès publié", default=False)
    results_published_at = models.DateTimeField("palmarès publié le", null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = "édition"
        verbose_name_plural = "éditions"

    @classmethod
    def load(cls):
        edition, _ = cls.objects.get_or_create(pk=1)
        return edition

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def clean(self):
        if self.opens_at and self.closes_at and self.closes_at <= self.opens_at:
            raise ValidationError({"closes_at": "La clôture doit être postérieure à l'ouverture."})

    def state(self, now=None):
        now = now or timezone.now()
        if now < self.opens_at:
            return self.State.UPCOMING
        if now < self.closes_at:
            return self.State.OPEN
        return self.State.CLOSED

    @property
    def is_open(self):
        return self.state() == self.State.OPEN

    @property
    def is_upcoming(self):
        return self.state() == self.State.UPCOMING

    @property
    def is_closed(self):
        return self.state() == self.State.CLOSED

    @property
    def results_public(self):
        return self.is_closed and self.results_published

    def target_dt(self, now=None):
        """Next meaningful date for the countdown."""
        now = now or timezone.now()
        state = self.state(now)
        if state == self.State.UPCOMING:
            return self.opens_at, "open"
        if state == self.State.OPEN:
            return self.closes_at, "close"
        return None, "closed"

    def __str__(self):
        return f"{self.title} — {self.state().label}"


class CategoryGroup(models.TextChoices):
    WORKS = "works", "Œuvres"
    CHARACTERS = "characters", "Personnages"
    MOMENTS = "moments", "Moments & musique"


class CategoryQuerySet(models.QuerySet):
    def with_counts(self):
        return self.annotate(nominee_total=models.Count("nominees", distinct=True))

    def visible(self):
        """Categories that can be shown to the public (active + 4–15 nominees)."""
        return self.with_counts().filter(is_active=True, nominee_total__gte=4, nominee_total__lte=15)


class Category(models.Model):
    name = models.CharField("nom", max_length=120, unique=True)
    slug = models.SlugField("slug", max_length=140, unique=True, blank=True)
    group = models.CharField("famille", max_length=20, choices=CategoryGroup.choices, default=CategoryGroup.WORKS)
    description = models.TextField("description", max_length=320, blank=True)
    kanji = models.CharField("kanji / symbole", max_length=12, blank=True)
    order = models.PositiveIntegerField("ordre", default=0, db_index=True)
    is_active = models.BooleanField("active", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CategoryQuerySet.as_manager()

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "catégorie"
        verbose_name_plural = "catégories"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:130] or "categorie"
            slug = base
            suffix = 2
            while Category.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("awards:category", kwargs={"slug": self.slug})

    @property
    def group_label(self):
        return CategoryGroup(self.group).label

    @property
    def group_kanji(self):
        return {
            CategoryGroup.WORKS: "作品",
            CategoryGroup.CHARACTERS: "キャラ",
            CategoryGroup.MOMENTS: "名場面",
        }.get(self.group, "")

    @property
    def nominee_count(self):
        # Uses the annotated count or the prefetch cache when available.
        if "nominee_total" in self.__dict__:
            return self.nominee_total
        return len(self.nominees.all())

    @property
    def is_ready(self):
        return 4 <= self.nominee_count <= 15

    @property
    def readiness_label(self):
        count = self.nominee_count
        if 4 <= count <= 15:
            return "Prête"
        if count < 4:
            return f"À compléter ({count}/4)"
        return f"Trop de nominés ({count}/15)"

    def __str__(self):
        return self.name


class Anime(models.Model):
    title = models.CharField("titre", max_length=180)
    original_title = models.CharField("titre original", max_length=180, blank=True)
    slug = models.SlugField("slug", max_length=200, unique=True, blank=True)
    synopsis = models.TextField("synopsis", max_length=600, blank=True)
    cover = models.ImageField("affiche", upload_to="animes/")
    year = models.PositiveSmallIntegerField("année", null=True, blank=True)
    studio = models.CharField("studio", max_length=120, blank=True)
    genres = models.CharField("genres", max_length=200, blank=True, help_text="Séparés par des virgules.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        verbose_name = "anime"
        verbose_name_plural = "animes"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:190] or "anime"
            slug = base
            suffix = 2
            while Anime.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def genre_list(self):
        return [g.strip() for g in self.genres.split(",") if g.strip()]

    def __str__(self):
        return self.title


class Nominee(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="nominees")
    anime = models.ForeignKey(Anime, null=True, blank=True, on_delete=models.SET_NULL, related_name="nominees")
    name = models.CharField("nom du nominé", max_length=180)
    subtitle = models.CharField("précision", max_length=220, blank=True, help_text="Studio, artiste, anime d'origine…")
    image = models.ImageField("image", upload_to="nominees/%Y/%m/", blank=True)
    order = models.PositiveIntegerField("ordre", default=0, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "nominé"
        verbose_name_plural = "nominés"
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="unique_nominee_name_per_category"),
        ]

    @property
    def image_url(self):
        if self.image:
            return self.image.url
        if self.anime and self.anime.cover:
            return self.anime.cover.url
        return f"{settings.STATIC_URL}img/nominee-placeholder.svg"

    @property
    def source_label(self):
        if self.anime:
            return self.anime.title
        return self.subtitle

    def __str__(self):
        return f"{self.name} — {self.category.name}"


class Vote(models.Model):
    """A voter's ordered ranking for one category (V1.1)."""

    voter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="votes")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="votes")
    ranking = models.JSONField("classement", default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["voter", "category"], name="unique_vote_per_voter_category"),
        ]
        verbose_name = "classement"
        verbose_name_plural = "classements"

    def clean(self):
        if self.voter_id and not self.voter.is_voter:
            raise ValidationError("Seuls les votants peuvent exprimer un vote.")
        ranking = self.ranking or []
        if not isinstance(ranking, list) or not all(isinstance(item, int) for item in ranking):
            raise ValidationError("Le classement doit être une liste d'identifiants de nominés.")
        if len(set(ranking)) != len(ranking):
            raise ValidationError("Un nominé ne peut figurer qu'une fois dans le classement.")

    @property
    def ranked_count(self):
        return len(self.ranking or [])

    def __str__(self):
        return f"{self.voter} → {self.category} ({self.ranked_count} classés)"


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    action = models.CharField("action", max_length=80)
    target_label = models.CharField("cible", max_length=200, blank=True)
    details = models.JSONField("détails", default=dict, blank=True)
    created_at = models.DateTimeField("date", default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "entrée du journal"
        verbose_name_plural = "journal d'activité"

    def __str__(self):
        return f"{self.action} — {self.target_label}"
