from rest_framework import serializers

from apps.finance.models import MoneyTransaction


class MoneyTransactionSerializer(serializers.ModelSerializer):
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)

    class Meta:
        model = MoneyTransaction
        fields = (
            "id",
            "outlet",
            "outlet_name",
            "user",
            "so",
            "amount",
            "type",
            "payment_mode",
            "bank",
            "image_url",
            "date",
            "created_by",
            "asm",
            "rsm",
            "zone",
            "created_at",
            "updated_at",
        )
