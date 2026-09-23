from django.db.models import Sum
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.targets.models import BrandTarget, CategoryTarget, UserTarget
from apps.targets.serializers.targets import (
    BrandTargetSerializer,
    CategoryTargetSerializer,
    UserTargetSerializer,
)
from apps.users.models import User


class UserTargetViewSet(viewsets.ModelViewSet):
    queryset = UserTarget.objects.select_related("user")
    serializer_class = UserTargetSerializer
    filterset_fields = ("user", "year", "month")

    @action(detail=False, methods=["put"], url_path="bulk")
    def bulk_update(self, request):
        items = request.data.get("targets") or request.data.get("items") or []
        saved = []
        for raw in items:
            obj, _ = UserTarget.objects.update_or_create(
                user_id=raw["user"],
                year=raw["year"],
                month=raw["month"],
                defaults={"tp": raw.get("tp", 0), "dp": raw.get("dp", 0)},
            )
            saved.append(obj)
        return Response(UserTargetSerializer(saved, many=True).data)

    @action(detail=False, methods=["get"], url_path="zone-wise")
    def zone_wise(self, request):
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        qs = UserTarget.objects.select_related("user")
        if year:
            qs = qs.filter(year=year)
        if month:
            qs = qs.filter(month=month)
        # roll up by user.zone
        rows = {}
        for t in qs:
            zone = t.user.zone or ""
            rows.setdefault(zone, {"zone": zone, "tp": 0, "dp": 0})
            rows[zone]["tp"] += float(t.tp)
            rows[zone]["dp"] += float(t.dp)
        return Response(list(rows.values()))


class CategoryTargetViewSet(viewsets.ModelViewSet):
    queryset = CategoryTarget.objects.select_related("user", "category")
    serializer_class = CategoryTargetSerializer
    filterset_fields = ("user", "year", "month", "category")


class BrandTargetViewSet(viewsets.ModelViewSet):
    queryset = BrandTarget.objects.select_related("user", "brand")
    serializer_class = BrandTargetSerializer
    filterset_fields = ("user", "year", "month", "brand")
