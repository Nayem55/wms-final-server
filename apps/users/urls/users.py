from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.users.views.users import MeView, UserViewSet

router = DefaultRouter()
router.register("", UserViewSet, basename="users")

urlpatterns = [
    path("me/", MeView.as_view(), name="users-me"),
    *router.urls,
]
