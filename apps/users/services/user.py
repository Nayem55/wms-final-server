from apps.users.repositories import UserRepository


class UserService:
    @staticmethod
    def get_profile(user_id: int):
        user = UserRepository.get_by_id(user_id)
        if user is None:
            raise LookupError("User not found.")
        return user

    @staticmethod
    def list_users():
        return UserRepository.list_active()
