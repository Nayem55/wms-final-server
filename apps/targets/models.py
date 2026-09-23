from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class UserTarget(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_targets")
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    tp = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    dp = models.DecimalField(max_digits=16, decimal_places=4, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "year", "month"], name="uniq_user_target_ym")]


class CategoryTarget(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="category_targets",
    )
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    category = models.ForeignKey("catalog.Category", on_delete=models.CASCADE, related_name="targets")
    target = models.DecimalField(max_digits=16, decimal_places=4, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "year", "month", "category"],
                name="uniq_category_target_ym",
            )
        ]


class BrandTarget(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="brand_targets")
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    brand = models.ForeignKey("catalog.Brand", on_delete=models.CASCADE, related_name="targets")
    target = models.DecimalField(max_digits=16, decimal_places=4, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "year", "month", "brand"], name="uniq_brand_target_ym")]
