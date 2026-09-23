from rest_framework import serializers

from apps.sales.models import Sale, SaleLine


class SaleLineSerializer(serializers.ModelSerializer):
    barcode = serializers.CharField(source="product.barcode", read_only=True)

    class Meta:
        model = SaleLine
        fields = (
            "id",
            "product",
            "barcode",
            "quantity",
            "tp",
            "dp",
            "mrp",
            "brand_name",
            "category_name",
        )


class SaleSerializer(serializers.ModelSerializer):
    lines = SaleLineSerializer(many=True)
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)

    class Meta:
        model = Sale
        fields = (
            "id",
            "user",
            "so",
            "asm",
            "rsm",
            "som",
            "zone",
            "outlet",
            "outlet_name",
            "route",
            "memo",
            "sale_date",
            "total_tp",
            "total_dp",
            "total_mrp",
            "customer",
            "lines",
            "created_at",
            "updated_at",
        )

    def create(self, validated_data):
        from apps.sales.services.sale import SaleService

        lines = validated_data.pop("lines")
        lines_data = [{**line, "unit_prices": True} for line in lines]
        return SaleService.create(lines_data=lines_data, **validated_data)

    def update(self, instance, validated_data):
        from apps.sales.services.sale import SaleService

        lines = validated_data.pop("lines", None)
        lines_data = (
            [{**line, "unit_prices": True} for line in lines]
            if lines is not None
            else None
        )
        return SaleService.update(instance, lines_data=lines_data, **validated_data)
