from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "phone_number",
            "username",
            "email",
            "first_name",
            "last_name",
            "avatar",
            "role",
            "outlet",
            "zone",
            "group",
            "asm",
            "rsm",
            "som",
            "is_active",
            "date_joined",
        )
        read_only_fields = ("id", "date_joined")


class UserWriteSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=8)

    class Meta:
        model = User
        fields = (
            "id",
            "phone_number",
            "username",
            "email",
            "first_name",
            "last_name",
            "avatar",
            "role",
            "outlet",
            "zone",
            "group",
            "asm",
            "rsm",
            "som",
            "password",
            "is_active",
        )

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        user = User(**validated_data)
        if not user.username:
            user.username = user.phone_number
        user.set_password(password or User.objects.make_random_password())
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        if password:
            instance.set_password(password)
        instance.save()
        return instance
