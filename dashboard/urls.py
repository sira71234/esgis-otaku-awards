from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("connexion/", views.admin_login, name="login"),
    path("", views.overview, name="overview"),
    # Categories & nominees
    path("categories/", views.categories_list, name="categories"),
    path("categories/nouvelle/", views.category_create, name="category_create"),
    path("categories/<int:pk>/", views.category_edit, name="category_edit"),
    path("categories/<int:pk>/deplacer/<str:direction>/", views.category_move, name="category_move"),
    path("categories/<int:pk>/supprimer/", views.category_delete, name="category_delete"),
    path("categories/<int:pk>/nominations/ajouter/", views.nominee_create, name="nominee_create"),
    # Nominees
    path("nominations/<int:pk>/modifier/", views.nominee_edit, name="nominee_edit"),
    path("nominations/<int:pk>/supprimer/", views.nominee_delete, name="nominee_delete"),
    path("nominations/<int:pk>/deplacer/<str:direction>/", views.nominee_move, name="nominee_move"),
    # Anime library
    path("animes/", views.animes_list, name="animes"),
    path("animes/ajouter/", views.anime_create, name="anime_create"),
    path("animes/<int:pk>/modifier/", views.anime_edit, name="anime_edit"),
    path("animes/<int:pk>/supprimer/", views.anime_delete, name="anime_delete"),
    # Participation, scores, accounts, admins
    path("participation/", views.participation, name="participation"),
    path("scores/", views.scores, name="scores"),
    path("comptes/", views.accounts_list, name="accounts"),
    path("comptes/<int:pk>/modifier/", views.account_edit, name="account_edit"),
    path("comptes/<int:pk>/bloquer/", views.account_toggle_block, name="account_toggle_block"),
    path("administrateurs/", views.admins_list_create, name="admins"),
    # Schedule, publication, club link
    path("horaires/", views.schedule, name="schedule"),
    path("horaires/publier/", views.results_publish, name="results_publish"),
    path("horaires/depublier/", views.results_unpublish, name="results_unpublish"),
    path("horaires/lien-club/regenerer/", views.club_link_regenerate, name="club_link_regenerate"),
    # Journal
    path("journal/", views.journal, name="journal"),
]
