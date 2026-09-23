
from django.db.models import F
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice
from apps.catalog.serializers.catalog import (
    BrandSerializer,
    CategorySerializer,
    PriceLevelSerializer,
    ProductPriceSerializer,
    ProductSerializer,
)
from apps.outlets.services.outlet import OutletService


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    search_fields = ("name",)
    filterset_fields = ("name",)

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk_create(self, request):
        names = request.data.get("names") or [
            r.get("name") for r in request.data.get("items", [])
        ]
        created = []
        for name in names:
            if not name:
                continue
            obj, was = Category.objects.get_or_create(name=str(name).strip())
            if was:
                created.append(obj)
        return Response(CategorySerializer(created, many=True).data, status=status.HTTP_201_CREATED)


class BrandViewSet(viewsets.ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    search_fields = ("name",)

    @action(detail=False, methods=["post"], url_path="sync-from-products")
    def sync_from_products(self, request):
        names = Product.objects.exclude(brand=None).values_list("brand__name", flat=True).distinct()
        created = 0
        for name in {n for n in names if n}:
            _, was = Brand.objects.get_or_create(name=name)
            created += int(was)
        return Response({"created": created})


class PriceLevelViewSet(viewsets.ModelViewSet):
    queryset = PriceLevel.objects.all()
    serializer_class = PriceLevelSerializer
    lookup_field = "name"
    search_fields = ("name", "display_name")


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related("category", "brand").prefetch_related("prices")
    serializer_class = ProductSerializer
    search_fields = ("barcode", "name")
    filterset_fields = ("category", "brand", "barcode")

    def perform_create(self, serializer):
        product = serializer.save()
        if self.request.data.get("with_warehouse_stocks"):
            OutletService.ensure_warehouse_stocks_for_product(product)

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk_upsert(self, request):
        items = request.data.get("products") or request.data.get("updatedProducts") or []
        upserted = 0
        for raw in items:
            barcode = str(raw.get("barcode", "")).strip()
            if not barcode:
                continue
            defaults = {
                k: raw[k]
                for k in ("name", "dp", "tp", "mrp", "promo_dp", "promo_tp")
                if k in raw
            }
            if "category" in raw:
                defaults["category_id"] = raw["category"]
            if "brand" in raw:
                defaults["brand_id"] = raw["brand"]
            Product.objects.update_or_create(barcode=barcode, defaults=defaults)
            upserted += 1
        return Response({"upserted": upserted})

    @action(detail=False, methods=["put"], url_path="promo-from-base")
    def promo_from_base(self, request):
        updated = Product.objects.update(promo_dp=F("dp"), promo_tp=F("tp"))
        return Response({"updated": updated})

    @action(detail=False, methods=["put"], url_path="rename-category")
    def rename_category(self, request):
        old, new = request.data.get("old_name"), request.data.get("new_name")
        cat_old = Category.objects.filter(name=old).first()
        cat_new, _ = Category.objects.get_or_create(name=new)
        n = Product.objects.filter(category=cat_old).update(category=cat_new)
        return Response({"updated": n})

    @action(detail=False, methods=["put"], url_path="rename-brand")
    def rename_brand(self, request):
        old, new = request.data.get("old_name"), request.data.get("new_name")
        b_old = Brand.objects.filter(name=old).first()
        b_new, _ = Brand.objects.get_or_create(name=new)
        n = Product.objects.filter(brand=b_old).update(brand=b_new)
        return Response({"updated": n})

    @action(detail=False, methods=["put"], url_path="bulk-from-excel")
    def bulk_from_excel(self, request):
        """Port of Node PUT /products/bulk-update-from-excel (JSON payload, not file parse)."""
        updates = request.data.get("updates") or []
        price_list_updates = request.data.get("price_list_updates") or []
        if not isinstance(updates, list):
            return Response({"detail": "Invalid update data"}, status=400)

        modified = 0
        for update in updates:
            pk = update.get("id") or update.get("_id")
            fields = update.get("update_fields") or update.get("updateFields") or {}
            if not pk or not fields:
                continue
            allowed = {
                k: fields[k]
                for k in ("name", "dp", "tp", "mrp", "promo_dp", "promo_tp", "barcode")
                if k in fields
            }
            if "category" in fields:
                allowed["category_id"] = fields["category"]
            if "brand" in fields:
                allowed["brand_id"] = fields["brand"]
            modified += Product.objects.filter(pk=pk).update(**allowed)

        price_updated = 0
        for price_update in price_list_updates:
            pk = price_update.get("id") or price_update.get("_id")
            outlet_name = price_update.get("outlet") or ""
            prices = price_update.get("prices") or {}
            product = Product.objects.filter(pk=pk).first()
            if not product:
                continue
            ProductPrice.objects.update_or_create(
                product=product,
                price_level=None,
                outlet_name=outlet_name,
                defaults={
                    "dp": prices.get("dp", 0),
                    "tp": prices.get("tp", 0),
                    "mrp": prices.get("mrp", 0),
                },
            )
            price_updated += 1

        return Response(
            {
                "message": "Bulk update from Excel completed",
                "modified_count": modified,
                "updated_price_lists": price_updated,
            }
        )


class ProductPriceViewSet(viewsets.ModelViewSet):
    queryset = ProductPrice.objects.select_related("product", "price_level")
    serializer_class = ProductPriceSerializer
    filterset_fields = ("product", "price_level", "outlet_name")

    @action(detail=False, methods=["post"], url_path="seed-defaults")
    def seed_defaults(self, request):
        """Port of update-pricelist: mt/shwapno/agora multipliers on base prices."""
        levels = {
            "mt": 0.95,
            "shwapno": 0.92,
            "agora": 0.90,
        }
        for name, mult in levels.items():
            pl, _ = PriceLevel.objects.get_or_create(name=name, defaults={"display_name": name})
            for p in Product.objects.all().iterator():
                ProductPrice.objects.update_or_create(
                    product=p,
                    price_level=pl,
                    outlet_name="",
                    defaults={
                        "dp": round(float(p.dp) * mult, 2),
                        "tp": round(float(p.tp) * mult, 2),
                        "mrp": round(float(p.mrp) * mult, 2),
                    },
                )
        return Response({"ok": True})
