
from rest_framework.routers import DefaultRouter
from apps.catalog.views.catalog import (
    BrandViewSet, CategoryViewSet, PriceLevelViewSet, ProductPriceViewSet, ProductViewSet,
)

router = DefaultRouter()
router.register("categories", CategoryViewSet)
router.register("brands", BrandViewSet)
router.register("price-levels", PriceLevelViewSet)
router.register("products", ProductViewSet)
router.register("product-prices", ProductPriceViewSet)
urlpatterns = router.urls
