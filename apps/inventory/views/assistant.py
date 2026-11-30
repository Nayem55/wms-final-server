from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventory.services.assistant import PAGE_SIZE
from apps.inventory.services.conversation import converse


class ConversationTurnSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=("user", "assistant"))
    content = serializers.CharField(max_length=1200)


class InventoryQuestionSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=2000)
    previous_question = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    resolved_lookup = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    history = ConversationTurnSerializer(many=True, max_length=6, required=False, default=list)
    page = serializers.IntegerField(min_value=1, max_value=100000, default=1)


class InventoryAssistantView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = InventoryQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        offset = (data["page"] - 1) * PAGE_SIZE
        return Response(
            converse(
                request.user, data["question"], offset, data["previous_question"],
                data["history"], data["resolved_lookup"],
            ),
        )
