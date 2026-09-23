from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class MoneyTransaction(BaseModel):
    outlet = models.ForeignKey(
        "outlets.Outlet", on_delete=models.PROTECT, related_name="money_transactions"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="money_transactions",
    )
    so = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    type = models.CharField(max_length=64)
    payment_mode = models.CharField(max_length=64, blank=True, default="")
    bank = models.CharField(max_length=255, blank=True, default="")
    image_url = models.URLField(blank=True, default="")
    date = models.DateField(null=True, blank=True)
    created_by = models.CharField(max_length=255, blank=True, default="")
    asm = models.CharField(max_length=255, blank=True, default="")
    rsm = models.CharField(max_length=255, blank=True, default="")
    zone = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-date", "-id"]
