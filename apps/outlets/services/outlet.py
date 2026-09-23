from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import Product
from apps.inventory.models import OutletStock
from apps.inventory.repositories.stock import OutletStockRepository
from apps.inventory.services.stock import _d
from apps.outlets.models import Outlet, get_canonical_warehouses


class OutletService:
    @classmethod
    @transaction.atomic
    def create_with_stocks(cls, *, name: str, **fields) -> Outlet:
        name = name.strip()
        if Outlet.objects.filter(name=name).exists():
            raise ValidationError({"name": "Outlet already exists."})
        outlet = Outlet.objects.create(name=name, **fields)
        stocks = [
            OutletStock(product=p, outlet=outlet)
            for p in Product.objects.all().iterator()
        ]
        OutletStock.objects.bulk_create(stocks, batch_size=500)
        return outlet

    @classmethod
    @transaction.atomic
    def rename(cls, outlet: Outlet, new_name: str) -> Outlet:
        new_name = new_name.strip()
        if new_name != outlet.name and Outlet.objects.filter(name=new_name).exists():
            raise ValidationError({"name": "Outlet name already taken."})
        outlet.name = new_name
        outlet.save()
        return outlet

    @classmethod
    @transaction.atomic
    def update_due(
        cls,
        outlet: Outlet,
        *,
        current_due=None,
        is_opening_voucher=False,
        new_opening_due=0,
    ) -> Outlet:
        if is_opening_voucher:
            add = _d(new_opening_due)
            outlet.opening_due += add
            outlet.current_due += add
        elif current_due is not None:
            outlet.current_due = _d(current_due)
        outlet.save(update_fields=["opening_due", "current_due", "updated_at"])
        return outlet

    @classmethod
    @transaction.atomic
    def reset_all_dues(cls) -> int:
        return Outlet.objects.update(current_due=Decimal("0"), opening_due=Decimal("0"))

    @classmethod
    @transaction.atomic
    def transfer_stock(cls, source: Outlet, target: Outlet) -> None:
        if source.pk == target.pk:
            raise ValidationError("Source and target must differ.")
        for row in OutletStock.objects.filter(outlet=source):
            dest = OutletStockRepository.get_or_create_row(row.product, target)
            dest.opening_stock += row.opening_stock
            dest.current_stock += row.current_stock
            dest.opening_stock_value_dp += row.opening_stock_value_dp
            dest.opening_stock_value_tp += row.opening_stock_value_tp
            dest.current_stock_value_dp += row.current_stock_value_dp
            dest.current_stock_value_tp += row.current_stock_value_tp
            dest.save()
            row.opening_stock = row.current_stock = Decimal("0")
            row.opening_stock_value_dp = row.opening_stock_value_tp = Decimal("0")
            row.current_stock_value_dp = row.current_stock_value_tp = Decimal("0")
            row.save()
        target.current_due = target.current_due + source.current_due
        target.opening_due = target.current_due
        target.save(update_fields=["current_due", "opening_due", "updated_at"])
        source.current_due = Decimal("0")
        source.save(update_fields=["current_due", "updated_at"])

    @classmethod
    @transaction.atomic
    def ensure_warehouse_stocks_for_product(cls, product: Product) -> None:
        for name in get_canonical_warehouses():
            outlet, _ = Outlet.objects.get_or_create(name=name)
            OutletStockRepository.get_or_create_row(product, outlet)
