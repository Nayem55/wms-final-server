from rest_framework import serializers

from apps.targets.models import BrandTarget, CategoryTarget, UserTarget


class UserTargetSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserTarget
        fields = ("id", "user", "year", "month", "tp", "dp", "created_at", "updated_at")


class CategoryTargetSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = CategoryTarget
        fields = (
            "id",
            "user",
            "year",
            "month",
            "category",
            "category_name",
            "target",
            "created_at",
            "updated_at",
        )


class BrandTargetSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)

    class Meta:
        model = BrandTarget
        fields = (
            "id",
            "user",
            "year",
            "month",
            "brand",
            "brand_name",
            "target",
            "created_at",
            "updated_at",
        )
