from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("connexion/", views.voter_login, name="voter_login"),
    path("connexion/google-demo/", views.demo_login, name="demo_login"),
    path("rejoindre/", views.club_code, name="club_code"),
    path("rejoindre/<str:code>/", views.club_invite, name="club_invite"),
    path("deconnexion/", views.logout_view, name="logout"),
]
