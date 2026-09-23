
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventory.models import OutletStock, OrderRequest, StockTransaction
from apps.inventory.serializers.inventory import (
    OrderRequestSerializer,
    OutletStockSerializer,
    StockTransactionSerializer,
)
from apps.inventory.services.invoice import InvoiceService
from apps.inventory.services.orders import OrderRequestService
from apps.inventory.services.reports import ReportService


class OutletStockViewSet(viewsets.ModelViewSet):
    queryset = OutletStock.objects.select_related("product", "outlet")
    serializer_class = OutletStockSerializer
    filterset_fields = ("product", "outlet", "product__barcode", "outlet__name")
    search_fields = ("product__barcode", "product__name", "outlet__name")


class StockTransactionViewSet(viewsets.ModelViewSet):
    queryset = StockTransaction.objects.select_related("product", "outlet", "user")
    serializer_class = StockTransactionSerializer
    filterset_fields = ("type", "outlet", "product", "invoice_no", "date", "user")
    search_fields = ("invoice_no", "product__barcode", "party_name")

    @action(detail=False, methods=["put", "delete"], url_path=r"invoice/(?P<invoice_no>[^/.]+)")
    def invoice(self, request, invoice_no=None):
        if request.method == "DELETE":
            n = InvoiceService.delete_invoice(invoice_no)
            return Response({"deleted": n})
        items = request.data.get("items", [])
        txns = InvoiceService.update_invoice(
            invoice_no,
            date=request.data.get("date"),
            type=request.data.get("type"),
            party_name=request.data.get("party_name"),
            items=items,
        )
        return Response(StockTransactionSerializer(txns, many=True).data)


class OrderRequestViewSet(viewsets.ModelViewSet):
    queryset = OrderRequest.objects.select_related("outlet", "transfer_to_outlet", "user").prefetch_related("items__product")
    serializer_class = OrderRequestSerializer
    filterset_fields = ("status", "type", "outlet", "invoice_no")
    search_fields = ("invoice_no", "party_name", "user_name")

    @action(detail=True, methods=["put"], url_path="status")
    def set_status(self, request, pk=None):
        order = self.get_object()
        status_val = request.data.get("status")
        order = OrderRequestService.set_status(order, status_val)
        return Response(OrderRequestSerializer(order).data)

    @action(detail=True, methods=["put"], url_path="items")
    def replace_items(self, request, pk=None):
        order = self.get_object()
        items = request.data.get("items", [])
        OrderRequestService.replace_items(order, items, date=request.data.get("date"))
        order.refresh_from_db()
        return Response(OrderRequestSerializer(order).data)


class StockMovementReportView(APIView):
    def get(self, request):
        outlet = request.query_params.get("outlet")
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        if not outlet or not start or not end:
            return Response(
                {"detail": "outlet, start_date, and end_date are required."},
                status=400,
            )
        return Response(
            ReportService.stock_movement(
                outlet_name=outlet, start_date=start, end_date=end
            )
        )


class OpeningStockReportView(APIView):
    def get(self, request):
        outlet_name = request.query_params.get("outlet")
        qs = OutletStock.objects.select_related("product", "outlet")
        if outlet_name:
            qs = qs.filter(outlet__name=outlet_name)
        data = [
            {
                "barcode": r.product.barcode,
                "name": r.product.name,
                "outlet": r.outlet.name,
                "opening_stock": r.opening_stock,
                "opening_stock_value_dp": r.opening_stock_value_dp,
                "opening_stock_value_tp": r.opening_stock_value_tp,
            }
            for r in qs
        ]
        return Response(data)


class CalculatedOpeningStockView(APIView):
    def get(self, request):
        outlet = request.query_params.get("outlet")
        end_date = request.query_params.get("end_date")
        if not outlet or not end_date:
            return Response(
                {"detail": "outlet and end_date are required."}, status=400
            )
        data = ReportService.calculated_opening(
            outlet_name=outlet, end_date=end_date
        )
        return Response(
            {"outlet": outlet, "as_of_date": end_date, "data": data}
        )


class AreaStockMovementView(APIView):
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
        return Response(
            ReportService.area_stock_movement(
                area_type=area_type,
                area_value=area_value,
                start_date=start,
                end_date=end,
            )
        )


class AreaOptionsView(APIView):
    def get(self, request):
        return Response(ReportService.area_options())
