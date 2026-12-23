from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve as media_serve

from awards.views import healthz

admin.site.site_header = "Otaku Awards 2026 — Administration Django"
admin.site.site_title = "Otaku Awards 2026"
admin.site.index_title = "Gestion de l'édition"

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("health/", healthz, name="health"),
    path("django-admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("espace-organisateurs/", include("dashboard.urls")),
    path("", include("accounts.urls")),
    path("", include("awards.urls")),
]

# Optional media serving (dev, or simple single-container production).
# Behind Nginx/Caddy, set SERVE_MEDIA=0 and let the proxy serve the media volume.
if settings.SERVE_MEDIA:
    urlpatterns += [
        re_path(
            r"^%s(?P<path>.*)$" % settings.MEDIA_URL.lstrip("/"),
            media_serve,
            {"document_root": settings.MEDIA_ROOT},
        )
    ]

handler403 = "awards.views.error_403"
handler404 = "awards.views.error_404"
handler500 = "awards.views.error_500"
