from django.urls import path

from . import views


urlpatterns = [
    path("", views.home_page, name="home_page"),
    path("data/", views.search_page, name="dataset_search"),
    path("datasets/search/", views.dataset_results, name="dataset_results"),
    path("datasets/<int:dataset_id>/", views.dataset_detail, name="dataset_detail"),
    path("datasets/<int:dataset_id>/download/", views.dataset_download, name="dataset_download"),
    path("help/", views.help_page, name="help_page"),
]
