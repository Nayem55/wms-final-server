from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.inventory.models import StockTransaction
from apps.inventory.services.stock import StockService, _d
from apps.sales.models import Sale, SaleLine


class SaleService:
    @staticmethod
    def _assert_today(sale_date) -> None:
        if sale_date and sale_date != timezone.localdate():
            raise ValidationError("Only today's sales reports can be modified.")

    @classmethod
    @transaction.atomic
    def create(cls, *, outlet, lines_data: list[dict], user=None, **fields) -> Sale:
        sale = Sale.objects.create(outlet=outlet, user=user, **fields)
        total_tp = total_dp = total_mrp = Decimal("0")
        for raw in lines_data:
            product = raw["product"]
            qty = _d(raw.get("quantity", 0))
            unit_tp = _d(raw.get("tp", 0))
            unit_dp = _d(raw.get("dp", 0))
            unit_mrp = _d(raw.get("mrp", 0))
            SaleLine.objects.create(
                sale=sale,
                product=product,
                quantity=qty,
                tp=unit_tp,
                dp=unit_dp,
                mrp=unit_mrp,
                brand_name=raw.get("brand_name")
                or (product.brand.name if product.brand_id else ""),
                category_name=raw.get("category_name")
                or (product.category.name if product.category_id else ""),
            )
            StockService.adjust(
                product=product,
                outlet=outlet,
                qty_delta=-qty,
                value_dp_delta=-qty * unit_dp,
                value_tp_delta=-qty * unit_tp,
                allow_negative=True,
            )
            StockTransaction.objects.update_or_create(
                product=product,
                outlet=outlet,
                date=sale.sale_date,
                type="secondary",
                defaults={
                    "quantity": qty,
                    "dp": unit_dp,
                    "tp": unit_tp,
                    "user": user,
                    "user_name": fields.get("so", ""),
                    "asm": fields.get("asm", ""),
                    "rsm": fields.get("rsm", ""),
                    "som": fields.get("som", ""),
                    "zone": fields.get("zone", ""),
                },
            )
            total_tp += unit_tp * qty
            total_dp += unit_dp * qty
            total_mrp += unit_mrp * qty
        if not fields.get("total_tp"):
            sale.total_tp = total_tp
            sale.total_dp = total_dp
            sale.total_mrp = total_mrp
            sale.save(update_fields=["total_tp", "total_dp", "total_mrp", "updated_at"])
        return sale

    @classmethod
    @transaction.atomic
    def update(cls, sale: Sale, *, lines_data: list[dict] | None = None, **fields) -> Sale:
        cls._assert_today(sale.sale_date)
        if lines_data is not None:
            old = {
                line.product_id: line
                for line in sale.lines.select_related("product")
            }
            new_by_product = {}
            for raw in lines_data:
                product = raw["product"]
                new_by_product[product.pk] = raw

            # reverse removed / adjust diffs
            for pid, line in old.items():
                new_raw = new_by_product.get(pid)
                new_qty = _d(new_raw.get("quantity", 0)) if new_raw else Decimal("0")
                diff = new_qty - _d(line.quantity)
                if diff != 0:
                    unit_dp = _d(new_raw.get("dp", line.dp) if new_raw else line.dp)
                    unit_tp = _d(new_raw.get("tp", line.tp) if new_raw else line.tp)
                    StockService.adjust(
                        product=line.product,
                        outlet=sale.outlet,
                        qty_delta=-diff,
                        value_dp_delta=-diff * unit_dp,
                        value_tp_delta=-diff * unit_tp,
                        allow_negative=True,
                    )

            for pid, raw in new_by_product.items():
                if pid not in old:
                    product = raw["product"]
                    qty = _d(raw.get("quantity", 0))
                    unit_dp, unit_tp = _d(raw.get("dp", 0)), _d(raw.get("tp", 0))
                    StockService.adjust(
                        product=product,
                        outlet=sale.outlet,
                        qty_delta=-qty,
                        value_dp_delta=-qty * unit_dp,
                        value_tp_delta=-qty * unit_tp,
                        allow_negative=True,
                    )

            SaleLine.all_objects.filter(sale=sale).delete()
            total_tp = total_dp = total_mrp = Decimal("0")
            for raw in lines_data:
                product = raw["product"]
                qty = _d(raw.get("quantity", 0))
                unit_tp = _d(raw.get("tp", 0))
                unit_dp = _d(raw.get("dp", 0))
                unit_mrp = _d(raw.get("mrp", 0))
                SaleLine.objects.create(
                    sale=sale,
                    product=product,
                    quantity=qty,
                    tp=unit_tp,
                    dp=unit_dp,
                    mrp=unit_mrp,
                    brand_name=raw.get("brand_name")
                    or (product.brand.name if product.brand_id else ""),
                    category_name=raw.get("category_name")
                    or (product.category.name if product.category_id else ""),
                )
                StockTransaction.objects.update_or_create(
                    product=product,
                    outlet=sale.outlet,
                    date=sale.sale_date,
                    type="secondary",
                    defaults={
                        "quantity": qty,
                        "dp": unit_dp,
                        "tp": unit_tp,
                        "user": fields.get("user", sale.user),
                        "user_name": fields.get("so", sale.so),
                        "asm": fields.get("asm", sale.asm),
                        "rsm": fields.get("rsm", sale.rsm),
                        "som": fields.get("som", sale.som),
                        "zone": fields.get("zone", sale.zone),
                    },
                )
                total_tp += unit_tp * qty
                total_dp += unit_dp * qty
                total_mrp += unit_mrp * qty
            fields.setdefault("total_tp", total_tp)
            fields.setdefault("total_dp", total_dp)
            fields.setdefault("total_mrp", total_mrp)

        for k, v in fields.items():
            setattr(sale, k, v)
        sale.save()
        return sale

    @classmethod
    @transaction.atomic
    def delete(cls, sale: Sale) -> None:
        cls._assert_today(sale.sale_date)
        for line in sale.lines.select_related("product"):
            StockService.adjust(
                product=line.product,
                outlet=sale.outlet,
                qty_delta=line.quantity,
                value_dp_delta=line.quantity * line.dp,
                value_tp_delta=line.quantity * line.tp,
                allow_negative=True,
            )
            StockTransaction.objects.filter(
                product=line.product,
                outlet=sale.outlet,
                date=sale.sale_date,
                type="secondary",
            ).delete()
        sale.delete()
