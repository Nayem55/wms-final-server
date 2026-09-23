
from django.db.models import Sum
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.inventory.models import OutletStock
from apps.inventory.repositories.stock import OutletRepository
from apps.outlets.models import Outlet
from apps.outlets.serializers.outlet import OutletSerializer
from apps.outlets.services.outlet import OutletService


class OutletViewSet(viewsets.ModelViewSet):
    queryset = Outlet.objects.all()
    serializer_class = OutletSerializer
    search_fields = ("name", "proprietor_name", "contact_number")
    lookup_field = "name"
    lookup_value_regex = "[^/]+"

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        name = data.pop("name")
        outlet = OutletService.create_with_stocks(name=name, **data)
        return Response(OutletSerializer(outlet).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        outlet = self.get_object()
        old_name = outlet.name
        ser = self.get_serializer(outlet, data=request.data, partial=kwargs.get("partial", False))
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        new_name = data.pop("name", old_name)
        for k, v in data.items():
            setattr(outlet, k, v)
        outlet.save()
        if new_name != old_name:
            outlet = OutletService.rename(outlet, new_name)
        return Response(OutletSerializer(outlet).data)

    @action(detail=True, methods=["put"], url_path="due")
    def due(self, request, name=None):
        outlet = self.get_object()
        OutletService.update_due(
            outlet,
            current_due=request.data.get("current_due"),
            is_opening_voucher=bool(request.data.get("is_opening_voucher")),
            new_opening_due=request.data.get("new_opening_due", 0),
        )
        outlet.refresh_from_db()
        return Response(OutletSerializer(outlet).data)

    @action(detail=False, methods=["post"], url_path="reset-dues")
    def reset_dues(self, request):
        return Response({"updated": OutletService.reset_all_dues()})

    @action(detail=False, methods=["post"], url_path="transfer-stock")
    def transfer_stock(self, request):
        source = OutletRepository.get_by_name_or_raise(request.data.get("source_outlet"))
        target = OutletRepository.get_by_name_or_raise(request.data.get("target_outlet"))
        OutletService.transfer_stock(source, target)
        return Response({"ok": True})

    @action(detail=True, methods=["get"], url_path="stock-value")
    def stock_value(self, request, name=None):
        outlet = self.get_object()
        return Response(
            OutletStock.objects.filter(outlet=outlet).aggregate(
                dp=Sum("current_stock_value_dp"),
                tp=Sum("current_stock_value_tp"),
                qty=Sum("current_stock"),
            )
        )
