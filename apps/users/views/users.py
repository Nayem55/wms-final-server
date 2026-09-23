from django.contrib.auth import get_user_model
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.users.serializers import UserSerializer
from apps.users.serializers.user import UserWriteSerializer
from apps.users.services import UserService

User = get_user_model()


class MeView(RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializer

    def get_object(self):
        return UserService.get_profile(self.request.user.pk)


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by("-date_joined")
    permission_classes = [IsAuthenticated]
    search_fields = ("phone_number", "username", "first_name", "email")
    filterset_fields = ("role", "outlet", "zone", "group", "asm", "rsm", "som", "is_active")

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return UserWriteSerializer
        return UserSerializer

    @action(detail=False, methods=["get"], url_path="field-values")
    def field_values(self, request):
        field = request.query_params.get("field", "zone")
        allowed = {"role", "outlet", "zone", "group", "asm", "rsm", "som"}
        if field not in allowed:
            return Response({"detail": "Invalid field."}, status=400)
        values = (
            User.objects.exclude(**{field: ""})
            .values_list(field, flat=True)
            .distinct()
            .order_by(field)
        )
        return Response(list(values))
