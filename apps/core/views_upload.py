import uuid
from pathlib import Path

from django.conf import settings
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class ImageUploadView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            return Response({"detail": "Missing file (field name must be `file`)."}, status=400)
        if not str(f.content_type or "").startswith("image/"):
            return Response({"detail": "Only image files are allowed."}, status=400)

        ext = Path(f.name).suffix or ".jpg"
        name = f"{uuid.uuid4().hex}{ext}"
        dest_dir = Path(settings.MEDIA_ROOT) / "avatars"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        with dest.open("wb") as out:
            for chunk in f.chunks():
                out.write(chunk)
        rel = f"{settings.MEDIA_URL}avatars/{name}"
        base = request.build_absolute_uri("/").rstrip("/")
        return Response({"secure_url": f"{base}{rel}"})
