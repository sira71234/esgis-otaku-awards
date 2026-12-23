from django import forms
from django.contrib import admin

from .models import Anime, AuditLog, Category, Edition, Nominee


@admin.register(Anime)
class AnimeAdmin(admin.ModelAdmin):
    list_display = ("title", "year", "studio", "nominees_count", "updated_at")
    search_fields = ("title", "original_title", "studio", "genres")
    list_filter = ("year", "studio")
    readonly_fields = ("slug", "created_at", "updated_at")
    fields = ("title", "original_title", "slug", "year", "studio", "genres", "synopsis", "cover", "created_at", "updated_at")

    @admin.display(description="Nominés liés")
    def nominees_count(self, obj):
        return obj.nominees.count()


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "group", "order", "is_active", "nominees_count", "is_ready_display")
    list_editable = ("order", "is_active")
    list_filter = ("group", "is_active")
    search_fields = ("name", "description")
    readonly_fields = ("slug", "created_at", "updated_at")
    fields = ("name", "slug", "group", "description", "kanji", "order", "is_active", "created_at", "updated_at")

    @admin.display(description="Nominés")
    def nominees_count(self, obj):
        return obj.nominees.count()

    @admin.display(description="Prête (4–15)", boolean=True)
    def is_ready_display(self, obj):
        return 4 <= obj.nominees.count() <= 15


class NomineeAdminForm(forms.ModelForm):
    class Meta:
        model = Nominee
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        image = cleaned.get("image")
        anime = cleaned.get("anime")
        existing_image = self.instance.image if self.instance and self.instance.pk else None
        if not image and not existing_image and not anime:
            raise forms.ValidationError(
                "Chaque nominé doit avoir une image : téléverse un fichier ou sélectionne un anime (son affiche servira d'image)."
            )
        return cleaned


@admin.register(Nominee)
class NomineeAdmin(admin.ModelAdmin):
    form = NomineeAdminForm
    list_display = ("name", "category", "anime", "order", "has_image")
    list_filter = ("category",)
    search_fields = ("name", "subtitle", "anime__title")
    autocomplete_fields = ("category", "anime")
    list_select_related = ("category", "anime")
    fields = ("category", "anime", "name", "subtitle", "image", "order")

    @admin.display(description="Image", boolean=True)
    def has_image(self, obj):
        return bool(obj.image or (obj.anime and obj.anime.cover))


@admin.register(Edition)
class EditionAdmin(admin.ModelAdmin):
    list_display = ("title", "opens_at", "closes_at", "results_published")
    readonly_fields = (
        "title",
        "year",
        "club_name",
        "tagline",
        "opens_at",
        "closes_at",
        "results_published",
        "results_published_at",
        "updated_at",
        "updated_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # Schedule and publication are handled by the super admin dashboard only.
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "target_label")
    list_filter = ("action",)
    search_fields = ("action", "target_label", "actor__display_name")
    readonly_fields = ("actor", "action", "target_label", "details", "created_at")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
