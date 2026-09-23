from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import Product
from apps.inventory.models import OutletStock, StockTransaction
from apps.inventory.repositories.stock import OutletStockRepository
from apps.outlets.models import Outlet


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


class StockService:
    """Single place for outlet stock mutations (order confirm, sales, invoices)."""

    SIGN = {
        "primary": 1,
        "market return": 1,
        "opening": 1,
        "return": 1,
        "secondary": -1,
        "office return": -1,
    }

    @classmethod
    def sign_for_type(cls, txn_type: str) -> int:
        return cls.SIGN.get(txn_type, 0)

    @classmethod
    @transaction.atomic
    def adjust(
        cls,
        *,
        product: Product,
        outlet: Outlet,
        qty_delta: Decimal,
        value_dp_delta: Decimal = Decimal("0"),
        value_tp_delta: Decimal = Decimal("0"),
        allow_negative: bool = False,
    ) -> OutletStock:
        row = OutletStockRepository.get_or_create_row(product, outlet)
        new_qty = row.current_stock + _d(qty_delta)
        if not allow_negative and new_qty < 0:
            raise ValidationError(
                f"Insufficient stock for {product.barcode} at {outlet.name}. "
                f"Available: {row.current_stock}, delta: {qty_delta}"
            )
        row.current_stock = new_qty
        row.current_stock_value_dp += _d(value_dp_delta)
        row.current_stock_value_tp += _d(value_tp_delta)
        row.save(
            update_fields=[
                "current_stock",
                "current_stock_value_dp",
                "current_stock_value_tp",
                "updated_at",
            ]
        )
        return row

    @classmethod
    def set_opening(cls, product, outlet, qty, dp, tp) -> OutletStock:
        row = OutletStockRepository.get_or_create_row(product, outlet)
        qty, dp, tp = _d(qty), _d(dp), _d(tp)
        row.opening_stock = qty
        row.current_stock = qty
        row.opening_stock_value_dp = qty * dp
        row.opening_stock_value_tp = qty * tp
        row.current_stock_value_dp = qty * dp
        row.current_stock_value_tp = qty * tp
        row.save()
        return row

    @classmethod
    def reverse_transaction(cls, txn: StockTransaction) -> None:
        sign = cls.sign_for_type(txn.type)
        qty = _d(txn.quantity)
        cls.adjust(
            product=txn.product,
            outlet=txn.outlet,
            qty_delta=-sign * qty,
            value_dp_delta=-sign * qty * _d(txn.dp),
            value_tp_delta=-sign * qty * _d(txn.tp),
            allow_negative=True,
        )
        if txn.type == "opening":
            row = OutletStockRepository.get_or_create_row(txn.product, txn.outlet)
            row.opening_stock = Decimal("0")
            row.save(update_fields=["opening_stock", "updated_at"])
