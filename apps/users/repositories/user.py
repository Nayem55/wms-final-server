from apps.users.models import User


class UserRepository:
    """Shared User query helpers — use when the same lookup appears in multiple places."""

    @staticmethod
    def get_by_phone(phone_number: str) -> User | None:
        return User.objects.filter(phone_number=phone_number.strip()).first()

    @staticmethod
    def get_by_id(user_id: int) -> User | None:
        return User.objects.filter(pk=user_id).first()

    @staticmethod
    def list_active():
        return User.objects.filter(is_active=True)
