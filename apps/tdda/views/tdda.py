from django.db.models import Sum
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.tdda.models import TddaRecord
from apps.tdda.serializers.tdda import TddaRecordSerializer
from apps.users.models import User


class TddaRecordViewSet(viewsets.ModelViewSet):
    queryset = TddaRecord.objects.select_related("user").prefetch_related("items")
    serializer_class = TddaRecordSerializer
    filterset_fields = ("user", "month")
    search_fields = ("notes", "user__phone_number")

    @action(detail=False, methods=["get"], url_path="users")
    def users(self, request):
        user_ids = TddaRecord.objects.values_list("user_id", flat=True).distinct()
        users = User.objects.filter(id__in=user_ids).values(
            "id", "phone_number", "username", "first_name", "role", "zone"
        )
        return Response(list(users))

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        qs = TddaRecord.objects.all()
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(month=month)
        return Response(
            {
                "total_expense": qs.aggregate(total=Sum("total_expense"))["total"] or 0,
                "records": qs.count(),
            }
        )

    @action(detail=False, methods=["get"], url_path="admin-report")
    def admin_report(self, request):
        qs = TddaRecord.objects.select_related("user")
        month = request.query_params.get("month")
        if month:
            qs = qs.filter(month=month)
        data = qs.values(
            "user_id",
            "user__phone_number",
            "user__username",
            "month",
        ).annotate(total_expense=Sum("total_expense"))
        return Response(list(data))
