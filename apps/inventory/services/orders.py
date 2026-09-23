from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.inventory.models import OrderRequest, OrderRequestItem, StockTransaction
from apps.inventory.repositories.stock import OutletStockRepository, ProductRepository
from apps.inventory.services.stock import StockService, _d


class OrderRequestService:
    @classmethod
    @transaction.atomic
    def set_status(cls, order: OrderRequest, status: str) -> OrderRequest:
        if status in ("completed", "confirmed"):
            status = OrderRequest.Status.CONFIRMED
        if status == OrderRequest.Status.CONFIRMED and order.status != OrderRequest.Status.CONFIRMED:
            cls._confirm(order)
        order.status = status
        order.save(update_fields=["status", "updated_at"])
        return order

    @classmethod
    def _confirm(cls, order: OrderRequest) -> None:
        for item in order.items.select_related("product", "from_product", "to_product"):
            qty = _d(item.quantity if item.quantity else item.new_stock)
            dp, tp = _d(item.dp), _d(item.tp)

            if order.type == "opening" and item.can_edit and item.product_id:
                StockService.set_opening(item.product, order.outlet, qty, dp, tp)
                cls._write_txn(order, item.product, order.outlet, qty, dp, tp, order.type)
            elif order.type in ("primary", "return") and item.product_id:
                StockService.adjust(
                    product=item.product,
                    outlet=order.outlet,
                    qty_delta=qty,
                    value_dp_delta=qty * dp,
                    value_tp_delta=qty * tp,
                )
                cls._write_txn(order, item.product, order.outlet, qty, dp, tp, order.type)
            elif order.type == "secondary" and item.product_id:
                StockService.adjust(
                    product=item.product,
                    outlet=order.outlet,
                    qty_delta=-qty,
                    value_dp_delta=-qty * dp,
                    value_tp_delta=-qty * tp,
                )
                cls._write_txn(order, item.product, order.outlet, qty, dp, tp, order.type)
            elif order.type == "office return" and item.product_id:
                if not order.transfer_to_outlet_id:
                    raise ValidationError("transfer_to_outlet required for office return.")
                StockService.adjust(
                    product=item.product,
                    outlet=order.outlet,
                    qty_delta=-qty,
                    value_dp_delta=-qty * dp,
                    value_tp_delta=-qty * tp,
                )
                StockService.adjust(
                    product=item.product,
                    outlet=order.transfer_to_outlet,
                    qty_delta=qty,
                    value_dp_delta=qty * dp,
                    value_tp_delta=qty * tp,
                )
                cls._write_txn(
                    order,
                    item.product,
                    order.outlet,
                    qty,
                    dp,
                    tp,
                    "office return",
                    transferred_to=order.transfer_to_outlet.name,
                )
                cls._write_txn(
                    order,
                    item.product,
                    order.transfer_to_outlet,
                    qty,
                    dp,
                    tp,
                    "market return",
                    transferred_from=order.outlet.name,
                )
            elif order.type == "transfer" and item.from_product_id and item.to_product_id:
                row = OutletStockRepository.get_or_create_row(item.from_product, order.outlet)
                if row.current_stock < qty:
                    raise ValidationError(
                        f"Insufficient stock for {item.from_product.barcode}. "
                        f"Available: {row.current_stock}"
                    )
                unit_dp = (
                    row.current_stock_value_dp / row.current_stock
                    if row.current_stock > 0
                    else Decimal("0")
                )
                unit_tp = (
                    row.current_stock_value_tp / row.current_stock
                    if row.current_stock > 0
                    else Decimal("0")
                )
                value_dp, value_tp = qty * unit_dp, qty * unit_tp
                StockService.adjust(
                    product=item.from_product,
                    outlet=order.outlet,
                    qty_delta=-qty,
                    value_dp_delta=-value_dp,
                    value_tp_delta=-value_tp,
                )
                StockService.adjust(
                    product=item.to_product,
                    outlet=order.outlet,
                    qty_delta=qty,
                    value_dp_delta=value_dp,
                    value_tp_delta=value_tp,
                )
                inv = order.transfer_no or order.invoice_no
                cls._write_txn(
                    order, item.from_product, order.outlet, qty, unit_dp, unit_tp, "secondary",
                    invoice_no=inv,
                )
                cls._write_txn(
                    order, item.to_product, order.outlet, qty, unit_dp, unit_tp, "primary",
                    invoice_no=inv,
                )
            elif item.product_id:
                cls._write_txn(order, item.product, order.outlet, qty, dp, tp, order.type)

    @staticmethod
    def _write_txn(
        order,
        product,
        outlet,
        qty,
        dp,
        tp,
        txn_type,
        *,
        transferred_to="",
        transferred_from="",
        invoice_no=None,
    ):
        StockTransaction.objects.create(
            product=product,
            outlet=outlet,
            type=txn_type,
            quantity=qty,
            date=order.date,
            user_name=order.user_name,
            user=order.user,
            dp=dp,
            tp=tp,
            asm=order.asm,
            rsm=order.rsm,
            zone=order.zone,
            invoice_no=invoice_no if invoice_no is not None else order.invoice_no,
            party_name=order.party_name,
            transferred_to=transferred_to,
            transferred_from=transferred_from,
        )

    @classmethod
    @transaction.atomic
    def replace_items(cls, order: OrderRequest, items_data: list[dict], date=None) -> OrderRequest:
        if order.status == OrderRequest.Status.CONFIRMED:
            raise ValidationError("Cannot edit items of a confirmed request.")
        OrderRequestItem.all_objects.filter(order_request=order).delete()
        for raw in items_data:
            barcode = raw.get("barcode")
            product = ProductRepository.get_by_barcode(barcode) if barcode else None
            from_p = (
                ProductRepository.get_by_barcode(raw["from_barcode"])
                if raw.get("from_barcode")
                else None
            )
            to_p = (
                ProductRepository.get_by_barcode(raw["to_barcode"])
                if raw.get("to_barcode")
                else None
            )
            OrderRequestItem.objects.create(
                order_request=order,
                product=product,
                from_product=from_p,
                to_product=to_p,
                quantity=_d(raw.get("quantity") or raw.get("qty") or raw.get("new_stock") or 0),
                new_stock=_d(raw["new_stock"]) if raw.get("new_stock") is not None else None,
                dp=_d(raw.get("dp") or raw.get("editableDP") or 0),
                tp=_d(raw.get("tp") or raw.get("editableTP") or 0),
                can_edit=bool(raw.get("can_edit") or raw.get("canEdit")),
            )
        if date is not None:
            order.date = date
            order.save(update_fields=["date", "updated_at"])
        return order
