from django.db.models import Sum
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.sales.models import Sale, SaleLine
from apps.sales.serializers.sale import SaleSerializer
from apps.sales.services.sale import SaleService


class SaleViewSet(viewsets.ModelViewSet):
    queryset = Sale.objects.select_related("outlet", "user").prefetch_related("lines__product")
    serializer_class = SaleSerializer
    filterset_fields = ("outlet", "user", "sale_date", "zone", "asm", "rsm")
    search_fields = ("memo", "customer", "so")

    def perform_destroy(self, instance):
        SaleService.delete(instance)

    def _month_filter(self, qs, field="sale_date"):
        month = self.request.query_params.get("month")
        if month:
            qs = qs.filter(**{f"{field}__startswith": month})
        return qs

    @action(detail=False, methods=["get"], url_path="brand-wise")
    def brand_wise(self, request):
        qs = SaleLine.objects.all()
        start, end = request.query_params.get("start_date"), request.query_params.get("end_date")
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(sale__sale_date__startswith=month)
        if start:
            qs = qs.filter(sale__sale_date__gte=start)
        if end:
            qs = qs.filter(sale__sale_date__lte=end)
        data = (
            qs.values("brand_name")
            .annotate(total_quantity=Sum("quantity"), total_mrp=Sum("mrp"), total_tp=Sum("tp"))
            .order_by("brand_name")
        )
        return Response(list(data))

    @action(detail=False, methods=["get"], url_path="zone-wise")
    def zone_wise(self, request):
        qs = self._month_filter(Sale.objects.all())
        data = qs.values("zone").annotate(
            total_tp=Sum("total_tp"), total_dp=Sum("total_dp"), total_mrp=Sum("total_mrp")
        )
        return Response(list(data))

    @action(detail=False, methods=["get"], url_path="category-wise")
    def category_wise(self, request):
        qs = SaleLine.objects.all()
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(sale__sale_date__startswith=month)
        data = qs.values("category_name").annotate(
            total_quantity=Sum("quantity"), total_tp=Sum("tp"), total_mrp=Sum("mrp")
        )
        return Response(list(data))

    @action(detail=False, methods=["get"], url_path="product-wise")
    def product_wise(self, request):
        qs = SaleLine.objects.select_related("product")
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(sale__sale_date__startswith=month)
        data = (
            qs.values("product__barcode", "product__name")
            .annotate(total_quantity=Sum("quantity"), total_tp=Sum("tp"), total_mrp=Sum("mrp"))
            .order_by("-total_quantity")
        )
        return Response(list(data))

    @action(detail=False, methods=["get"], url_path="top-products")
    def top_products(self, request):
        limit = int(request.query_params.get("limit", 10))
        return Response(
            list(
                SaleLine.objects.values("product__barcode", "product__name")
                .annotate(total_quantity=Sum("quantity"))
                .order_by("-total_quantity")[:limit]
            )
        )

    @action(detail=False, methods=["get"], url_path="top-categories")
    def top_categories(self, request):
        limit = int(request.query_params.get("limit", 10))
        return Response(
            list(
                SaleLine.objects.values("category_name")
                .annotate(total_quantity=Sum("quantity"))
                .order_by("-total_quantity")[:limit]
            )
        )

    @action(detail=False, methods=["get"], url_path="top-dealers")
    def top_dealers(self, request):
        limit = int(request.query_params.get("limit", 10))
        return Response(
            list(
                Sale.objects.values("outlet__name")
                .annotate(total_tp=Sum("total_tp"))
                .order_by("-total_tp")[:limit]
            )
        )

    @action(detail=False, methods=["get"], url_path="daily")
    def daily(self, request):
        qs = Sale.objects.all()
        day = request.query_params.get("date")
        if day:
            qs = qs.filter(sale_date=day)
        return Response(
            list(
                qs.values("sale_date").annotate(
                    total_tp=Sum("total_tp"),
                    total_dp=Sum("total_dp"),
                    total_mrp=Sum("total_mrp"),
                )
            )
        )
