
from rest_framework.routers import DefaultRouter
from apps.outlets.views.outlet import OutletViewSet

router = DefaultRouter()
router.register("", OutletViewSet, basename="outlets")
urlpatterns = router.urls
