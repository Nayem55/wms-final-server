from django.urls import path

from apps.core.views_upload import ImageUploadView

urlpatterns = [
    path("upload/", ImageUploadView.as_view(), name="media-upload"),
]
