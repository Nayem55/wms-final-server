from django.db import models

from apps.core.models import BaseModel


def get_canonical_warehouses() -> list[str]:
    return list(Outlet.objects.values_list("name", flat=True).order_by("name"))


class Outlet(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    proprietor_name = models.CharField(max_length=255, blank=True, default="")
    address = models.TextField(blank=True, default="")
    contact_number = models.CharField(max_length=64, blank=True, default="")
    nid_number = models.CharField(max_length=64, blank=True, default="")
    bin_number = models.CharField(max_length=64, blank=True, default="")
    tin_number = models.CharField(max_length=64, blank=True, default="")
    attachment = models.URLField(blank=True, default="")
    current_due = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    opening_due = models.DecimalField(max_digits=16, decimal_places=4, default=0)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
