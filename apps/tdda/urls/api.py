from rest_framework.routers import DefaultRouter

from apps.tdda.views.tdda import TddaRecordViewSet

router = DefaultRouter()
router.register("", TddaRecordViewSet, basename="tdda")
urlpatterns = router.urls
