from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.finance.views.finance import (
    AreaFinancialMovementView,
    FinancialMovementReportView,
    MoneyTransactionViewSet,
    OpeningDueReportView,
)

router = DefaultRouter()
router.register("money-transactions", MoneyTransactionViewSet)

urlpatterns = [
    path("reports/financial-movement/", FinancialMovementReportView.as_view()),
    path("reports/opening-due/", OpeningDueReportView.as_view()),
    path("reports/area-financial-movement/", AreaFinancialMovementView.as_view()),
    path("", include(router.urls)),
]
