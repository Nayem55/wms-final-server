from rest_framework.routers import DefaultRouter

from apps.targets.views.targets import (
    BrandTargetViewSet,
    CategoryTargetViewSet,
    UserTargetViewSet,
)

router = DefaultRouter()
router.register("user-targets", UserTargetViewSet)
router.register("category-targets", CategoryTargetViewSet)
router.register("brand-targets", BrandTargetViewSet)
urlpatterns = router.urls
