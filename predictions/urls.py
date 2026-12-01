from django.urls import path

from . import views


app_name = "predictions"

urlpatterns = [
    path("", views.prediction_explorer, name="explorer"),
    path(
        "download/<int:prediction_id>/<str:file_kind>/",
        views.download_prediction_file,
        name="download",
    ),
]
