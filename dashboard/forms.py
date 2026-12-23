from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.models import User
from accounts.services import ensure_organizer_group
from awards.models import Anime, Category, Edition, Nominee
from awards.services import MAX_NOMINEES, MIN_NOMINEES

UserModel = get_user_model()


def _style_fields(form):
    for name, field in form.fields.items():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "checkbox-input")
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            widget.attrs.setdefault("class", "field-input select-input")
        elif isinstance(widget, forms.FileInput):
            widget.attrs.setdefault("class", "file-input")
        elif isinstance(widget, forms.Textarea):
            widget.attrs.setdefault("class", "field-input textarea-input")
        else:
            widget.attrs.setdefault("class", "field-input")
    return form


class AdminLoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(
            attrs={
                "autofocus": True,
                "autocomplete": "email",
                "placeholder": "prenom@otaku.esgis",
                "class": "field-input",
            }
        ),
    )
    password = forms.CharField(
        label="Mot de passe",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "placeholder": "••••••••", "class": "field-input"}
        ),
    )

    error_messages = {
        "invalid_login": "E-mail ou mot de passe incorrect. Vérifie tes identifiants.",
        "inactive": "Ce compte est désactivé.",
    }

    def confirm_login_allowed(self, user):
        if getattr(user, "is_blocked", False):
            raise ValidationError("Ce compte est bloqué. Contacte un super admin.", code="blocked")
        super().confirm_login_allowed(user)
        if user.role not in {User.Role.ADMIN, User.Role.SUPER_ADMIN}:
            raise ValidationError(
                "Ce compte n'a pas accès à l'espace organisateurs. Utilise la connexion votant.",
                code="not_admin",
            )


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "group", "description", "kanji", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Ex. Meilleur générique"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Une phrase pour donner envie de voter…"}),
            "kanji": forms.TextInput(attrs={"placeholder": "Ex. 音楽"}),
        }
        help_texts = {
            "kanji": "Court texte japonais affiché en décor (facultatif).",
            "description": "Maximum 320 caractères.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_fields(self)
        self.fields["is_active"].help_text = "Une catégorie active doit compter entre 4 et 15 nominés pour être votable."

    def clean_name(self):
        return (self.cleaned_data["name"] or "").strip()

    def clean_description(self):
        return (self.cleaned_data.get("description") or "").strip()


class AnimeSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        anime = getattr(value, "instance", None)
        if anime is not None:
            option["attrs"]["data-title"] = anime.title
            option["attrs"]["data-studio"] = anime.studio or ""
            option["attrs"]["data-cover"] = anime.cover.url if anime.cover else ""
        return option


class NomineeForm(forms.ModelForm):
    class Meta:
        model = Nominee
        fields = ["anime", "name", "subtitle", "image"]
        widgets = {
            "anime": AnimeSelect(attrs={"data-action": "anime-select"}),
            "name": forms.TextInput(attrs={"placeholder": "Ex. Frieren — Saison 2", "data-nominee-name": ""}),
            "subtitle": forms.TextInput(attrs={"placeholder": "Studio, artiste, anime d'origine…"}),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }
        help_texts = {
            "anime": "Facultatif pour un personnage ou une chanson. L'affiche de l'anime peut servir d'image.",
            "image": "JPG, PNG ou WebP. Laisse vide pour utiliser l'affiche de l'anime sélectionné.",
        }

    def __init__(self, *args, category=None, **kwargs):
        super().__init__(*args, **kwargs)
        if category is None and self.instance and self.instance.pk:
            category = self.instance.category
        self.category = category
        self.fields["anime"].required = False
        self.fields["anime"].queryset = Anime.objects.order_by("title")
        empty_label = "— Aucun anime lié —"
        self.fields["anime"].empty_label = empty_label
        _style_fields(self)

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise ValidationError("Le nom du nominé est obligatoire.")
        qs = Nominee.objects.filter(category=self.category, name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("Ce nominé existe déjà dans cette catégorie.")
        return name

    def clean_subtitle(self):
        return (self.cleaned_data.get("subtitle") or "").strip()

    def clean(self):
        cleaned = super().clean()
        image = cleaned.get("image")
        anime = cleaned.get("anime")
        existing_image = self.instance.image if self.instance and self.instance.pk else None
        if not image and not existing_image and not anime:
            self.add_error("image", "Ajoute une image ou sélectionne un anime dont l'affiche servira d'image.")
        if self.category is not None and not self.instance.pk:
            if self.category.nominees.count() >= MAX_NOMINEES:
                raise ValidationError(f"Cette catégorie compte déjà {MAX_NOMINEES} nominés (maximum autorisé).")
        return cleaned


class AnimeForm(forms.ModelForm):
    class Meta:
        model = Anime
        fields = ["title", "original_title", "year", "studio", "genres", "synopsis", "cover"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Ex. Frieren : Au-delà de la fin du voyage"}),
            "original_title": forms.TextInput(attrs={"placeholder": "Titre original (facultatif)"}),
            "year": forms.NumberInput(attrs={"min": 1950, "max": 2035, "placeholder": "2026"}),
            "studio": forms.TextInput(attrs={"placeholder": "Ex. MADHOUSE"}),
            "genres": forms.TextInput(attrs={"placeholder": "Fantasy, Aventure, Drame"}),
            "synopsis": forms.Textarea(attrs={"rows": 4, "placeholder": "Deux phrases pour planter le décor."}),
            "cover": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_fields(self)
        self.fields["synopsis"].widget.attrs.setdefault("maxlength", 600)

    def clean_title(self):
        return (self.cleaned_data["title"] or "").strip()

    def clean_synopsis(self):
        return (self.cleaned_data.get("synopsis") or "").strip()

    def clean_genres(self):
        return (self.cleaned_data.get("genres") or "").strip()


class AccountProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["display_name", "email", "is_internal"]
        widgets = {
            "display_name": forms.TextInput(attrs={"autocomplete": "off"}),
            "email": forms.EmailInput(attrs={"autocomplete": "off"}),
        }
        help_texts = {
            "is_internal": "Profil interne : sa voix pèse 65 % du score final (au lieu de 35 % pour un externe).",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        is_voter = self.instance.role == User.Role.VOTER
        if not is_voter:
            self.fields.pop("is_internal", None)
        _style_fields(self)
        self.is_voter_target = is_voter

    def clean_display_name(self):
        name = (self.cleaned_data.get("display_name") or "").strip()
        if not name:
            raise ValidationError("Le nom affiché est obligatoire.")
        return name

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        qs = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("Cette adresse e-mail est déjà utilisée par un autre compte.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.strip().lower()
        if commit:
            user.save()
        return user


class AdminCreateForm(forms.Form):
    display_name = forms.CharField(
        label="Nom affiché",
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Ex. Kodjo Amevor", "autocomplete": "off"}),
    )
    email = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(attrs={"placeholder": "prenom@otaku.esgis", "autocomplete": "off"}),
    )
    password1 = forms.CharField(
        label="Mot de passe",
        widget=forms.PasswordInput(attrs={"placeholder": "8 caractères minimum", "autocomplete": "new-password"}),
        help_text="8 caractères minimum, pas uniquement des chiffres.",
    )
    password2 = forms.CharField(
        label="Confirmer le mot de passe",
        widget=forms.PasswordInput(attrs={"placeholder": "Répète le mot de passe", "autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_fields(self)

    def clean_display_name(self):
        name = (self.cleaned_data.get("display_name") or "").strip()
        if not name:
            raise ValidationError("Le nom affiché est obligatoire.")
        return name

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Un compte existe déjà avec cette adresse e-mail.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
        elif p1:
            candidate = User(email=cleaned.get("email", ""), display_name=cleaned.get("display_name", ""))
            try:
                validate_password(p1, user=candidate)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        user = UserModel.objects.create_user(
            email=self.cleaned_data["email"],
            password=self.cleaned_data["password1"],
            display_name=self.cleaned_data["display_name"],
            role=User.Role.ADMIN,
        )
        ensure_organizer_group(user)
        return user


class ScheduleForm(forms.ModelForm):
    opens_at = forms.DateTimeField(
        label="Ouverture du vote",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "class": "field-input"}
        ),
        help_text="Le vote s'ouvre automatiquement à cette date.",
    )
    closes_at = forms.DateTimeField(
        label="Clôture du vote",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local", "class": "field-input"}
        ),
        help_text="Le vote se ferme automatiquement à cette date.",
    )

    class Meta:
        model = Edition
        fields = ["opens_at", "closes_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tz = timezone.get_current_timezone()
        if self.instance and self.instance.pk:
            self.initial["opens_at"] = timezone.localtime(self.instance.opens_at, tz).strftime("%Y-%m-%dT%H:%M")
            self.initial["closes_at"] = timezone.localtime(self.instance.closes_at, tz).strftime("%Y-%m-%dT%H:%M")

    def clean(self):
        cleaned = super().clean()
        opens = cleaned.get("opens_at")
        closes = cleaned.get("closes_at")
        now = timezone.now()
        if opens and closes and closes > opens:
            if self.instance.results_published and closes > now:
                raise ValidationError(
                    "Le palmarès est déjà publié. Dépublie-le avant de replanifier un vote encore ouvert."
                )
            if closes > now:
                active = list(Category.objects.with_counts().filter(is_active=True).order_by("order", "id"))
                if not active:
                    raise ValidationError("Active au moins une catégorie avant de programmer le vote.")
                not_ready = [
                    c for c in active if not (MIN_NOMINEES <= c.nominee_total <= MAX_NOMINEES)
                ]
                if not_ready:
                    names = ", ".join(f"{c.name} ({c.nominee_total}/{MIN_NOMINEES})" for c in not_ready[:4])
                    suffix = "…" if len(not_ready) > 4 else ""
                    raise ValidationError(
                        "Complète (4 à 15 nominés) ou désactive ces catégories avant de programmer le vote : "
                        f"{names}{suffix}."
                    )
        return cleaned

    def save(self, commit=True):
        edition = super().save(commit=False)
        edition.pk = 1
        if commit:
            edition.save()
        return edition
