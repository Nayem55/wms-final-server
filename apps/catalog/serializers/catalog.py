
from rest_framework import serializers
from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "created_at", "updated_at")


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ("id", "name", "created_at", "updated_at")


class PriceLevelSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceLevel
        fields = ("id", "name", "display_name", "created_at", "updated_at")


class ProductPriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductPrice
        fields = ("id", "product", "price_level", "outlet_name", "dp", "tp", "mrp")


class ProductSerializer(serializers.ModelSerializer):
    prices = ProductPriceSerializer(many=True, read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    brand_name = serializers.CharField(source="brand.name", read_only=True)

    class Meta:
        model = Product
        fields = (
            "id", "barcode", "name", "category", "brand", "category_name", "brand_name",
            "dp", "tp", "mrp", "promo_dp", "promo_tp", "prices", "created_at", "updated_at",
        )
