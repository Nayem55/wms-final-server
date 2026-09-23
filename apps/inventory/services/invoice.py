from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.inventory.models import StockTransaction
from apps.inventory.services.stock import StockService, _d


class InvoiceService:
    @classmethod
    @transaction.atomic
    def delete_invoice(cls, invoice_no: str) -> int:
        txns = list(StockTransaction.objects.filter(invoice_no=invoice_no))
        if not txns:
            raise NotFound("Invoice not found.")
        for txn in txns:
            StockService.reverse_transaction(txn)
            txn.delete()
        return len(txns)

    @classmethod
    @transaction.atomic
    def update_invoice(cls, invoice_no: str, *, date=None, type=None, party_name=None, items: list[dict]):
        txns = {t.pk: t for t in StockTransaction.objects.filter(invoice_no=invoice_no)}
        if not txns:
            raise NotFound("Invoice not found.")
        keep_ids = set()
        for raw in items:
            pk = raw.get("id") or raw.get("_id")
            if pk is None:
                raise ValidationError("Each item needs id.")
            pk = int(pk)
            keep_ids.add(pk)
            txn = txns.get(pk)
            if txn is None:
                raise ValidationError(f"Unknown transaction id {pk}")
            StockService.reverse_transaction(txn)
            new_qty = _d(raw.get("quantity", txn.quantity))
            new_type = type or txn.type
            txn.quantity = new_qty
            txn.type = new_type
            if date is not None:
                txn.date = date
            if party_name is not None:
                txn.party_name = party_name
            txn.save()
            StockService.adjust(
                product=txn.product,
                outlet=txn.outlet,
                qty_delta=StockService.sign_for_type(new_type) * new_qty,
                value_dp_delta=StockService.sign_for_type(new_type) * new_qty * _d(txn.dp),
                value_tp_delta=StockService.sign_for_type(new_type) * new_qty * _d(txn.tp),
                allow_negative=True,
            )
            if new_type == "opening":
                StockService.set_opening(txn.product, txn.outlet, new_qty, txn.dp, txn.tp)
        for pk, txn in txns.items():
            if pk not in keep_ids:
                StockService.reverse_transaction(txn)
                txn.delete()
        return list(StockTransaction.objects.filter(invoice_no=invoice_no))
