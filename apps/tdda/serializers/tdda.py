from rest_framework import serializers

from apps.tdda.models import TddaExpenseItem, TddaRecord


class TddaExpenseItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = TddaExpenseItem
        fields = ("id", "title", "amount", "date", "note")


class TddaRecordSerializer(serializers.ModelSerializer):
    items = TddaExpenseItemSerializer(many=True, required=False)
    user_phone = serializers.CharField(source="user.phone_number", read_only=True)

    class Meta:
        model = TddaRecord
        fields = (
            "id",
            "user",
            "user_phone",
            "month",
            "total_expense",
            "notes",
            "items",
            "created_at",
            "updated_at",
        )

    def create(self, validated_data):
        items = validated_data.pop("items", [])
        record = TddaRecord.objects.create(**validated_data)
        total = 0
        for item in items:
            obj = TddaExpenseItem.objects.create(record=record, **item)
            total += float(obj.amount)
        if items:
            record.total_expense = total
            record.save(update_fields=["total_expense", "updated_at"])
        return record

    def update(self, instance, validated_data):
        items = validated_data.pop("items", None)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        instance.save()
        if items is not None:
            TddaExpenseItem.all_objects.filter(record=instance).delete()
            total = 0
            for item in items:
                obj = TddaExpenseItem.objects.create(record=instance, **item)
                total += float(obj.amount)
            instance.total_expense = total
            instance.save(update_fields=["total_expense", "updated_at"])
        return instance
