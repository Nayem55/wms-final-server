from django.db.models import Sum
from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.finance.models import MoneyTransaction
from apps.finance.serializers.finance import MoneyTransactionSerializer
from apps.inventory.models import StockTransaction
from apps.outlets.models import Outlet


class MoneyTransactionViewSet(viewsets.ModelViewSet):
    queryset = MoneyTransaction.objects.select_related("outlet", "user")
    serializer_class = MoneyTransactionSerializer
    filterset_fields = ("outlet", "type", "date", "user", "zone", "asm", "rsm")
    search_fields = ("so", "bank", "created_by")


class FinancialMovementReportView(APIView):
    def get(self, request):
        outlet_name = request.query_params.get("outlet")
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        outlet = Outlet.objects.filter(name=outlet_name).first() if outlet_name else None
        opening_due = outlet.opening_due if outlet else 0
        qs = MoneyTransaction.objects.all()
        if outlet:
            qs = qs.filter(outlet=outlet)
        if start:
            qs = qs.filter(date__gte=start)
        if end:
            qs = qs.filter(date__lte=end)
        return Response(
            {
                "opening_due": opening_due,
                "movements": list(qs.values("type").annotate(total=Sum("amount"))),
            }
        )


class OpeningDueReportView(APIView):
    def get(self, request):
        qs = Outlet.objects.all()
        if name := request.query_params.get("outlet"):
            qs = qs.filter(name=name)
        return Response(
            [
                {
                    "outlet": o.name,
                    "opening_due": o.opening_due,
                    "current_due": o.current_due,
                }
                for o in qs
            ]
        )


class AreaFinancialMovementView(APIView):
    def get(self, request):
        area_type = request.query_params.get("area_type")
        area_value = request.query_params.get("area_value")
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        if not all([area_type, area_value, start, end]):
            return Response(
                {
                    "detail": "area_type, area_value, start_date, and end_date are required."
                },
                status=400,
            )
        field_map = {"ASM": "asm", "RSM": "rsm", "Zone": "zone", "SOM": "som"}
        field = field_map.get(area_type)
        if not field:
            return Response({"detail": "Invalid area_type"}, status=400)

        qs = MoneyTransaction.objects.filter(**{field: area_value})
        qs = qs.filter(date__gte=start, date__lte=end)
        return Response(
            {
                "area_type": area_type,
                "area_value": area_value,
                "movements": list(qs.values("type").annotate(total=Sum("amount"))),
                "outlets": list(
                    StockTransaction.objects.filter(**{field: area_value})
                    .values_list("outlet__name", flat=True)
                    .distinct()
                ),
            }
        )
