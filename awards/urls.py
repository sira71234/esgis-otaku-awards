from django.urls import path

from . import views

app_name = "awards"

urlpatterns = [
    path("", views.home, name="home"),
    path("categories/", views.categories_list, name="categories"),
    path("categories/<slug:slug>/", views.category_detail, name="category"),
    path("categories/<slug:slug>/voter/", views.vote_submit, name="vote_submit"),
    path("voter/", views.ballot, name="ballot"),
    path("resultats/", views.results, name="results"),
    path("reglement/", views.rules, name="rules"),
]
