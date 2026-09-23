from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class OutletStock(BaseModel):
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.CASCADE, related_name="outlet_stocks"
    )
    outlet = models.ForeignKey(
        "outlets.Outlet", on_delete=models.CASCADE, related_name="stocks"
    )
    opening_stock = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    current_stock = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    opening_stock_value_dp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    opening_stock_value_tp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    current_stock_value_dp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    current_stock_value_tp = models.DecimalField(max_digits=16, decimal_places=4, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "outlet"], name="uniq_product_outlet_stock")
        ]


class StockTransaction(BaseModel):
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, related_name="stock_transactions"
    )
    outlet = models.ForeignKey(
        "outlets.Outlet", on_delete=models.PROTECT, related_name="stock_transactions"
    )
    type = models.CharField(max_length=64)
    quantity = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    date = models.DateField(null=True, blank=True)
    user_name = models.CharField(max_length=255, blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_transactions",
    )
    dp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    tp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    asm = models.CharField(max_length=255, blank=True, default="")
    rsm = models.CharField(max_length=255, blank=True, default="")
    som = models.CharField(max_length=255, blank=True, default="")
    zone = models.CharField(max_length=255, blank=True, default="")
    invoice_no = models.CharField(max_length=128, blank=True, default="", db_index=True)
    party_name = models.CharField(max_length=255, blank=True, default="")
    transferred_to = models.CharField(max_length=255, blank=True, default="")
    transferred_from = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-date", "-id"]


class OrderRequest(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"

    invoice_no = models.CharField(max_length=128, blank=True, default="", db_index=True)
    transfer_no = models.CharField(max_length=128, blank=True, default="")
    type = models.CharField(max_length=64)
    outlet = models.ForeignKey(
        "outlets.Outlet", on_delete=models.PROTECT, related_name="order_requests"
    )
    transfer_to_outlet = models.ForeignKey(
        "outlets.Outlet",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="incoming_order_requests",
    )
    date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING
    )
    asm = models.CharField(max_length=255, blank=True, default="")
    rsm = models.CharField(max_length=255, blank=True, default="")
    zone = models.CharField(max_length=255, blank=True, default="")
    user_name = models.CharField(max_length=255, blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_requests",
    )
    party_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]


class OrderRequestItem(BaseModel):
    order_request = models.ForeignKey(
        OrderRequest, on_delete=models.CASCADE, related_name="items"
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="order_request_items",
        null=True,
        blank=True,
    )
    from_product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="transfer_from_items",
        null=True,
        blank=True,
    )
    to_product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="transfer_to_items",
        null=True,
        blank=True,
    )
    quantity = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    new_stock = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    dp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    tp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    can_edit = models.BooleanField(default=False)
