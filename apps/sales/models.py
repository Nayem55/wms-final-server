from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class Sale(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales",
    )
    so = models.CharField(max_length=255, blank=True, default="")
    asm = models.CharField(max_length=255, blank=True, default="")
    rsm = models.CharField(max_length=255, blank=True, default="")
    som = models.CharField(max_length=255, blank=True, default="")
    zone = models.CharField(max_length=255, blank=True, default="")
    outlet = models.ForeignKey(
        "outlets.Outlet", on_delete=models.PROTECT, related_name="sales"
    )
    route = models.CharField(max_length=255, blank=True, default="")
    memo = models.CharField(max_length=255, blank=True, default="")
    sale_date = models.DateField(null=True, blank=True)
    total_tp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    total_dp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    total_mrp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    customer = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-sale_date", "-id"]


class SaleLine(BaseModel):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, related_name="sale_lines"
    )
    quantity = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    tp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    dp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    mrp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    brand_name = models.CharField(max_length=255, blank=True, default="")
    category_name = models.CharField(max_length=255, blank=True, default="")
