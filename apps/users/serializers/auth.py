from rest_framework import serializers


class RegisterSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=32)
    password = serializers.CharField(write_only=True, min_length=8)
    username = serializers.CharField(max_length=150, required=False, allow_blank=True)
    role = serializers.CharField(max_length=16, required=False, default="WH")
    outlet = serializers.CharField(max_length=255, required=False, allow_blank=True)
    zone = serializers.CharField(max_length=255, required=False, allow_blank=True)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)


class LoginSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=32)
    password = serializers.CharField(write_only=True)
