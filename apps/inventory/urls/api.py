from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory.views.assistant import InventoryAssistantView
from apps.inventory.views.inventory import (
    AreaOptionsView,
    AreaStockMovementView,
    CalculatedOpeningStockView,
    OpeningStockReportView,
    OrderRequestViewSet,
    OutletStockViewSet,
    StockMovementReportView,
    StockTransactionViewSet,
)

router = DefaultRouter()
router.register("stocks", OutletStockViewSet)
router.register("stock-transactions", StockTransactionViewSet)
router.register("order-requests", OrderRequestViewSet)

urlpatterns = [
    path("assistant/", InventoryAssistantView.as_view()),
    path("reports/stock-movement/", StockMovementReportView.as_view()),
    path("reports/opening-stocks/", OpeningStockReportView.as_view()),
    path("reports/calculated-opening-stocks/", CalculatedOpeningStockView.as_view()),
    path("reports/area-stock-movement/", AreaStockMovementView.as_view()),
    path("reports/area-options/", AreaOptionsView.as_view()),
    path("", include(router.urls)),
]
