from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class TddaRecord(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tdda_records"
    )
    month = models.CharField(max_length=7, db_index=True)  # YYYY-MM
    total_expense = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    notes = models.TextField(blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "month"], name="uniq_tdda_user_month")
        ]


class TddaExpenseItem(BaseModel):
    record = models.ForeignKey(TddaRecord, on_delete=models.CASCADE, related_name="items")
    title = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=512, blank=True, default="")
