
from rest_framework import serializers
from apps.inventory.models import OutletStock, OrderRequest, OrderRequestItem, StockTransaction


class OutletStockSerializer(serializers.ModelSerializer):
    barcode = serializers.CharField(source="product.barcode", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)

    class Meta:
        model = OutletStock
        fields = (
            "id", "product", "outlet", "barcode", "product_name", "outlet_name",
            "opening_stock", "current_stock",
            "opening_stock_value_dp", "opening_stock_value_tp",
            "current_stock_value_dp", "current_stock_value_tp",
            "created_at", "updated_at",
        )


class StockTransactionSerializer(serializers.ModelSerializer):
    barcode = serializers.CharField(source="product.barcode", read_only=True)
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)

    class Meta:
        model = StockTransaction
        fields = (
            "id", "product", "outlet", "barcode", "outlet_name", "type", "quantity", "date",
            "user", "user_name", "dp", "tp", "asm", "rsm", "som", "zone",
            "invoice_no", "party_name", "transferred_to", "transferred_from",
            "created_at", "updated_at",
        )


class OrderRequestItemSerializer(serializers.ModelSerializer):
    barcode = serializers.CharField(source="product.barcode", read_only=True, allow_null=True)

    class Meta:
        model = OrderRequestItem
        fields = (
            "id", "product", "from_product", "to_product", "barcode",
            "quantity", "new_stock", "dp", "tp", "can_edit",
        )


class OrderRequestSerializer(serializers.ModelSerializer):
    items = OrderRequestItemSerializer(many=True, required=False)
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)

    class Meta:
        model = OrderRequest
        fields = (
            "id", "invoice_no", "transfer_no", "type", "outlet", "outlet_name",
            "transfer_to_outlet", "date", "status", "asm", "rsm", "zone",
            "user", "user_name", "party_name", "items", "created_at", "updated_at",
        )

    def create(self, validated_data):
        items = validated_data.pop("items", [])
        order = OrderRequest.objects.create(**validated_data)
        for item in items:
            OrderRequestItem.objects.create(order_request=order, **item)
        return order
