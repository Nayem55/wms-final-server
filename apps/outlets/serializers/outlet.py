
from rest_framework import serializers
from apps.outlets.models import Outlet

class OutletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Outlet
        fields = (
            "id", "name", "proprietor_name", "address", "contact_number",
            "nid_number", "bin_number", "tin_number", "attachment",
            "current_due", "opening_due", "created_at", "updated_at",
        )
