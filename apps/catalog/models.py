from django.db import models

from apps.core.models import BaseModel


class Category(BaseModel):
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Brand(BaseModel):
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PriceLevel(BaseModel):
    name = models.CharField(max_length=255, unique=True)
    display_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.display_name or self.name


class Product(BaseModel):
    barcode = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=512)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="products", null=True, blank=True
    )
    brand = models.ForeignKey(
        Brand, on_delete=models.PROTECT, related_name="products", null=True, blank=True
    )
    dp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    tp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    mrp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    promo_dp = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    promo_tp = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.barcode} — {self.name}"


class ProductPrice(BaseModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prices")
    price_level = models.ForeignKey(
        PriceLevel, on_delete=models.CASCADE, related_name="product_prices", null=True, blank=True
    )
    outlet_name = models.CharField(max_length=255, blank=True, default="")
    dp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    tp = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    mrp = models.DecimalField(max_digits=14, decimal_places=4, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "price_level", "outlet_name"],
                name="uniq_product_price_level_outlet",
            )
        ]
