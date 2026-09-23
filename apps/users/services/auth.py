from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed, ValidationError

from apps.users.models import User
from apps.users.repositories import UserRepository


class AuthService:
    @staticmethod
    @transaction.atomic
    def register(
        *,
        phone_number: str,
        password: str,
        username: str = "",
        role: str = User.Role.WH,
        outlet: str = "",
        zone: str = "",
        first_name: str = "",
    ) -> tuple[User, str]:
        phone = phone_number.strip()
        if UserRepository.get_by_phone(phone):
            raise ValidationError({"phone_number": "Already registered."})

        user = User.objects.create_user(
            username=username.strip() or phone,
            phone_number=phone,
            password=password,
            role=role or User.Role.WH,
            outlet=outlet or "",
            zone=zone or "",
            first_name=first_name or "",
        )
        token, _ = Token.objects.get_or_create(user=user)
        return user, token.key

    @staticmethod
    def login(*, phone_number: str, password: str) -> tuple[User, str]:
        user = authenticate(username=phone_number.strip(), password=password)
        if user is None:
            raise AuthenticationFailed("Invalid phone number or password.")
        token, _ = Token.objects.get_or_create(user=user)
        return user, token.key

    @staticmethod
    def logout(*, user: User) -> None:
        Token.objects.filter(user=user).delete()
