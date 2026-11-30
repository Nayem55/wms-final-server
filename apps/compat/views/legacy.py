"""Node-compatible HTTP endpoints so Uni-frontend can talk to Django."""

from __future__ import annotations

import json
from calendar import monthrange
from collections import defaultdict
from datetime import date

from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.authentication import TokenAuthentication, SessionAuthentication

from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice
from apps.compat.shapes import (
    node_brand,
    node_category,
    node_outlet,
    node_pricelevel,
    node_product,
    node_stock_block,
    node_user,
)
from apps.finance.models import MoneyTransaction
from apps.inventory.models import OutletStock, OrderRequest, OrderRequestItem, StockTransaction
from apps.inventory.repositories.stock import OutletRepository, ProductRepository
from apps.inventory.services.invoice import InvoiceService
from apps.inventory.services.orders import OrderRequestService
from apps.inventory.services.reports import ReportService
from apps.inventory.services.stock import _d
from apps.outlets.models import Outlet
from apps.outlets.services.outlet import OutletService
from apps.sales.models import Sale, SaleLine
from apps.sales.services.sale import SaleService
from apps.targets.models import BrandTarget, CategoryTarget, UserTarget
from apps.tdda.models import TddaExpenseItem, TddaRecord
from apps.users.models import User
from apps.users.services import AuthService
from apps.compat.views.legacy_extra import _parse_query_date


def _auth():
    return [TokenAuthentication, SessionAuthentication]


def _ok_auth():
    return {"authentication_classes": _auth(), "permission_classes": [IsAuthenticated]}


# ---------- auth ----------

@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def login(request):
    phone = request.data.get("phone_number") or request.data.get("number") or ""
    password = request.data.get("password") or ""
    try:
        user, token = AuthService.login(phone_number=phone, password=password)
    except Exception as exc:
        return Response({"message": str(exc)}, status=400)
    return Response({"user": node_user(user), "token": token, "message": "Login successful"})


@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def signup(request):
    phone = request.data.get("phone_number") or request.data.get("number") or ""
    try:
        user, token = AuthService.register(
            phone_number=phone,
            password=request.data.get("password") or "",
            username=request.data.get("username") or "",
            role=request.data.get("role") or User.Role.WH,
            outlet=request.data.get("outlet") or "",
            zone=request.data.get("zone") or "",
            first_name=request.data.get("name") or request.data.get("first_name") or "",
        )
    except Exception as exc:
        return Response({"message": str(exc)}, status=400)
    return Response({"user": node_user(user), "token": token, "message": "Signup successful"}, status=201)


# ---------- users ----------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_all_users(request):
    return Response([node_user(u) for u in User.objects.all()])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user_field_values(request):
    field = request.query_params.get("field", "zone")
    allowed = {"role", "outlet", "zone", "group", "asm", "rsm", "som"}
    if field not in allowed:
        return Response({"message": "Invalid field"}, status=400)
    values = list(
        User.objects.exclude(**{field: ""})
        .values_list(field, flat=True)
        .distinct()
        .order_by(field)
    )
    return Response(values)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_user(request):
    data = request.data
    phone = data.get("number") or data.get("phone_number")
    user = User(
        phone_number=phone,
        username=data.get("username") or phone,
        first_name=data.get("name") or "",
        email=data.get("email") or "",
        role=data.get("role") or User.Role.WH,
        outlet=data.get("outlet") or "",
        zone=data.get("zone") or "",
        group=data.get("group") or "",
        asm=data.get("asm") or "",
        rsm=data.get("rsm") or "",
        som=data.get("som") or "",
    )
    user.set_password(data.get("password") or "changeme123")
    user.save()
    return Response(node_user(user), status=201)


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_user(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    data = request.data
    mapping = {
        "number": "phone_number",
        "phone_number": "phone_number",
        "name": "first_name",
        "email": "email",
        "role": "role",
        "outlet": "outlet",
        "zone": "zone",
        "group": "group",
        "asm": "asm",
        "rsm": "rsm",
        "som": "som",
        "avatar": "avatar",
        "avatarUrl": "avatar",
        "username": "username",
    }
    for src, dst in mapping.items():
        if src in data:
            setattr(user, dst, data[src])
    if data.get("password"):
        user.set_password(data["password"])
    user.save()
    return Response(node_user(user))


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_user(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    user.delete()
    return Response({"message": "Deleted"})


# ---------- catalog ----------

@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def categories(request):
    if request.method == "GET":
        # Node returns plain name strings for dropdowns
        return Response(list(Category.objects.order_by("name").values_list("name", flat=True)))
    obj, _ = Category.objects.get_or_create(name=str(request.data.get("name", "")).strip())
    return Response(node_category(obj), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def all_category(request):
    return Response([node_category(c) for c in Category.objects.all()])


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def category_detail(request, pk):
    obj = get_object_or_404(Category, pk=pk)
    if "name" in request.data:
        obj.name = request.data["name"]
        obj.save()
    return Response(node_category(obj))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def brands(request):
    if request.method == "GET":
        # Node returns plain name strings for dropdowns
        return Response(list(Brand.objects.order_by("name").values_list("name", flat=True)))
    obj, _ = Brand.objects.get_or_create(name=str(request.data.get("name", "")).strip())
    return Response(node_brand(obj), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def all_brands(request):
    return Response([node_brand(b) for b in Brand.objects.all()])


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def brand_detail(request, pk):
    obj = get_object_or_404(Brand, pk=pk)
    if "name" in request.data:
        obj.name = request.data["name"]
        obj.save()
    return Response(node_brand(obj))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def pricelevels(request):
    if request.method == "GET":
        return Response([node_pricelevel(p) for p in PriceLevel.objects.all()])
    obj = PriceLevel.objects.create(
        name=request.data.get("name"),
        display_name=request.data.get("displayName") or request.data.get("display_name") or "",
    )
    return Response(node_pricelevel(obj), status=201)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def pricelevel_detail(request, name):
    obj = get_object_or_404(PriceLevel, name=name)
    if request.method == "DELETE":
        obj.delete()
        return Response({"message": "Deleted"})
    obj.name = request.data.get("name", obj.name)
    obj.display_name = (
        request.data.get("displayName")
        or request.data.get("display_name")
        or obj.display_name
    )
    obj.save()
    return Response(node_pricelevel(obj))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def product_categories(request):
    return Response(list(Category.objects.values_list("name", flat=True).order_by("name")))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def products(request):
    if request.method == "GET":
        qs = Product.objects.select_related("category", "brand").prefetch_related("prices")
        page = int(request.query_params.get("page") or 1)
        page_size = 25
        total = qs.count()
        start = (page - 1) * page_size
        items = [node_product(p) for p in qs[start : start + page_size]]
        return Response(
            {
                "products": items,
                "data": items,
                "results": items,
                "totalPages": max(1, (total + page_size - 1) // page_size),
                "total": total,
                "count": total,
            }
        )
    data = request.data
    cat = None
    brand = None
    if data.get("category"):
        cat, _ = Category.objects.get_or_create(name=str(data["category"]).strip())
    if data.get("brand"):
        brand, _ = Brand.objects.get_or_create(name=str(data["brand"]).strip())
    product = Product.objects.create(
        barcode=data.get("barcode"),
        name=data.get("name"),
        category=cat,
        brand=brand,
        dp=_d(data.get("dp", 0)),
        tp=_d(data.get("tp", 0)),
        mrp=_d(data.get("mrp", 0)),
    )
    if data.get("with_warehouse_stocks") or True:
        OutletService.ensure_warehouse_stocks_for_product(product)
    return Response(node_product(product), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def all_products(request):
    qs = Product.objects.select_related("category", "brand").prefetch_related("prices")
    return Response([node_product(p) for p in qs])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def all_product(request):
    return all_products(request)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def product_detail(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("category", "brand").prefetch_related("prices"),
        pk=pk,
    )
    if request.method == "DELETE":
        product.delete()
        return Response({"message": "Deleted"})
    data = request.data
    for field in ("name", "barcode"):
        if field in data:
            setattr(product, field, data[field])
    for field in ("dp", "tp", "mrp"):
        if field in data:
            setattr(product, field, _d(data[field]))
    if "category" in data and data["category"]:
        product.category, _ = Category.objects.get_or_create(name=str(data["category"]).strip())
    if "brand" in data and data["brand"]:
        product.brand, _ = Brand.objects.get_or_create(name=str(data["brand"]).strip())
    product.save()
    return Response(node_product(product))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_product(request):
    search = request.query_params.get("search") or ""
    typ = request.query_params.get("type") or "name"
    qs = Product.objects.select_related("category", "brand").prefetch_related("prices")
    if typ == "barcode":
        qs = qs.filter(barcode__iexact=search)
    else:
        qs = qs.filter(Q(name__icontains=search) | Q(barcode__icontains=search))
    return Response([node_product(p) for p in qs[:50]])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_import_products(request):
    items = request.data.get("updatedProducts") or request.data.get("products") or []
    upserted = 0
    for raw in items:
        barcode = str(raw.get("barcode", "")).strip()
        if not barcode:
            continue
        defaults = {
            k: raw[k] for k in ("name", "dp", "tp", "mrp") if k in raw
        }
        if raw.get("category"):
            cat, _ = Category.objects.get_or_create(name=str(raw["category"]).strip())
            defaults["category"] = cat
        if raw.get("brand"):
            brand, _ = Brand.objects.get_or_create(name=str(raw["brand"]).strip())
            defaults["brand"] = brand
        Product.objects.update_or_create(barcode=barcode, defaults=defaults)
        upserted += 1
    return Response({"upserted": upserted, "modifiedCount": upserted})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_products_category(request):
    old = request.data.get("old_name") or request.data.get("oldCategory")
    new = request.data.get("new_name") or request.data.get("newCategory")
    cat_old = Category.objects.filter(name=old).first()
    cat_new, _ = Category.objects.get_or_create(name=new)
    n = Product.objects.filter(category=cat_old).update(category=cat_new)
    return Response({"modifiedCount": n, "updated": n})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_products_brand(request):
    old = request.data.get("old_name") or request.data.get("oldBrand")
    new = request.data.get("new_name") or request.data.get("newBrand")
    b_old = Brand.objects.filter(name=old).first()
    b_new, _ = Brand.objects.get_or_create(name=new)
    n = Product.objects.filter(brand=b_old).update(brand=b_new)
    return Response({"modifiedCount": n, "updated": n})


# ---------- outlets / stock ----------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_outlets(request):
    return Response(list(Outlet.objects.values_list("name", flat=True).order_by("name")))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_outlets_full(request):
    return Response([node_outlet(o) for o in Outlet.objects.all()])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_new_outlet(request):
    data = request.data
    name = data.get("name") or data.get("outlet_name")
    outlet = OutletService.create_with_stocks(
        name=name,
        proprietor_name=data.get("proprietorName") or data.get("proprietor_name") or "",
        address=data.get("address") or "",
        contact_number=data.get("contactNumber") or data.get("contact_number") or "",
        nid_number=data.get("nidNumber") or data.get("nid_number") or "",
        bin_number=data.get("binNumber") or data.get("bin_number") or "",
        tin_number=data.get("tinNumber") or data.get("tin_number") or "",
        attachment=data.get("attachment") or "",
    )
    return Response({"message": "Outlet created", "outlet": node_outlet(outlet)}, status=201)


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_outlet(request, outlet_name):
    outlet = OutletRepository.get_by_name_or_raise(outlet_name)
    data = request.data
    new_name = data.get("name") or data.get("outlet_name") or outlet.name
    for field, key in (
        ("proprietor_name", "proprietorName"),
        ("proprietor_name", "proprietor_name"),
        ("address", "address"),
        ("contact_number", "contactNumber"),
        ("contact_number", "contact_number"),
        ("nid_number", "nidNumber"),
        ("nid_number", "nid_number"),
    ):
        if key in data:
            setattr(outlet, field, data[key])
    outlet.save()
    if new_name != outlet_name:
        outlet = OutletService.rename(outlet, new_name)
    return Response({"message": "Updated", "outlet": node_outlet(outlet)})


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_outlet(request, outlet_name):
    outlet = OutletRepository.get_by_name_or_raise(outlet_name)
    outlet.delete()
    return Response({"message": "Deleted"})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def transfer_outlet_stock(request):
    source = OutletRepository.get_by_name_or_raise(
        request.data.get("sourceOutlet") or request.data.get("source_outlet")
    )
    target = OutletRepository.get_by_name_or_raise(
        request.data.get("targetOutlet") or request.data.get("target_outlet")
    )
    OutletService.transfer_stock(source, target)
    return Response({"message": "Stock transferred"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_due(request):
    outlet = OutletRepository.get_by_name_or_raise(request.data.get("outlet"))
    OutletService.update_due(
        outlet,
        current_due=request.data.get("currentDue") or request.data.get("current_due"),
        is_opening_voucher=bool(
            request.data.get("isOpeningVoucher") or request.data.get("is_opening_voucher")
        ),
        new_opening_due=request.data.get("newOpeningDue") or request.data.get("new_opening_due") or 0,
    )
    outlet.refresh_from_db()
    return Response(node_outlet(outlet))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_due(request, outlet_name):
    outlet = OutletRepository.get_by_name_or_raise(outlet_name)
    return Response({"current_due": float(outlet.current_due), "opening_due": float(outlet.opening_due)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def stock_value(request, outlet_name):
    outlet = OutletRepository.get_by_name_or_raise(outlet_name)
    agg = OutletStock.objects.filter(outlet=outlet).aggregate(
        dp=Sum("current_stock_value_dp"),
        tp=Sum("current_stock_value_tp"),
        qty=Sum("current_stock"),
    )
    return Response(agg)


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def outlet_stock(request):
    barcode = request.query_params.get("barcode") or request.data.get("barcode")
    outlet_name = request.query_params.get("outlet") or request.data.get("outlet")
    product = ProductRepository.get_by_barcode_or_raise(barcode) if barcode else None
    outlet = OutletRepository.get_by_name_or_raise(outlet_name) if outlet_name else None
    if request.method == "GET":
        if product and outlet:
            row = OutletStock.objects.filter(product=product, outlet=outlet).first()
            if row:
                block = node_stock_block(row)
            else:
                block = {
                    "openingStock": 0,
                    "currentStock": 0,
                    "openingStockValueDP": 0,
                    "openingStockValueTP": 0,
                    "currentStockValueDP": 0,
                    "currentStockValueTP": 0,
                }
            return Response({"stock": block, "barcode": barcode, "outlet": outlet_name})
        qs = OutletStock.objects.select_related("product", "outlet")
        if product:
            qs = qs.filter(product=product)
        if outlet:
            qs = qs.filter(outlet=outlet)
        return Response(
            [
                {
                    "barcode": r.product.barcode,
                    "outlet": r.outlet.name,
                    "outlet_stocks": {r.outlet.name: node_stock_block(r)},
                    **node_stock_block(r),
                }
                for r in qs[:500]
            ]
        )
    # PUT update
    row, _ = OutletStock.objects.get_or_create(product=product, outlet=outlet)
    data = request.data
    if "currentStock" in data or "current_stock" in data:
        row.current_stock = _d(data.get("currentStock", data.get("current_stock")))
    if "openingStock" in data or "opening_stock" in data:
        row.opening_stock = _d(data.get("openingStock", data.get("opening_stock")))
    row.save()
    return Response({"stock": node_stock_block(row)})


# ---------- orders / stock txns ----------

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def primary_request(request):
    data = request.data
    outlet = OutletRepository.get_by_name_or_raise(data.get("outlet"))
    order_date = _parse_query_date(data.get("date"))
    order = OrderRequest.objects.create(
        invoice_no=data.get("invoiceNo") or data.get("invoice_no") or "",
        type=data.get("type") or "primary",
        outlet=outlet,
        date=order_date,
        status=OrderRequest.Status.PENDING,
        asm=data.get("asm") or "",
        rsm=data.get("rsm") or "",
        zone=data.get("zone") or "",
        user_name=data.get("user") or data.get("name") or "",
        user=request.user if request.user.is_authenticated else None,
        party_name=data.get("partyName") or data.get("party_name") or "",
        transfer_to_outlet=(
            OutletRepository.get_by_name(data.get("transferToOutlet"))
            if data.get("transferToOutlet")
            else None
        ),
    )
    for item in data.get("items") or []:
        product = ProductRepository.get_by_barcode(item.get("barcode"))
        OrderRequestItem.objects.create(
            order_request=order,
            product=product,
            quantity=_d(item.get("quantity") or item.get("qty") or item.get("primary") or 0),
            new_stock=_d(item["newStock"]) if item.get("newStock") is not None else None,
            dp=_d(item.get("dp") or item.get("editableDP") or 0),
            tp=_d(item.get("tp") or item.get("editableTP") or 0),
            can_edit=bool(item.get("canEdit") or item.get("can_edit")),
            from_product=ProductRepository.get_by_barcode(item["from_barcode"]) if item.get("from_barcode") else None,
            to_product=ProductRepository.get_by_barcode(item["to_barcode"]) if item.get("to_barcode") else None,
        )
    return Response({"success": True, "_id": str(order.pk), "id": order.pk}, status=201)


def _compat_order_status(status: str) -> str:
    """Node stores confirmed; some admin screens label it completed."""
    if status == OrderRequest.Status.CONFIRMED:
        return "confirmed"
    return status


def _order_request_item_doc(item: OrderRequestItem, order_type: str) -> dict:
    if order_type == "transfer":
        return {
            "from_barcode": item.from_product.barcode if item.from_product_id else "",
            "to_barcode": item.to_product.barcode if item.to_product_id else "",
            "from_name": item.from_product.name if item.from_product_id else "Unknown Product",
            "to_name": item.to_product.name if item.to_product_id else "Unknown Product",
            "quantity": float(item.quantity),
            "dp": float(item.dp),
            "tp": float(item.tp),
            "canEdit": item.can_edit,
            "newStock": float(item.new_stock) if item.new_stock is not None else None,
        }
    return {
        "barcode": item.product.barcode if item.product_id else "",
        "name": item.product.name if item.product_id else "Unknown Product",
        "quantity": float(item.quantity),
        "dp": float(item.dp),
        "tp": float(item.tp),
        "canEdit": item.can_edit,
        "newStock": float(item.new_stock) if item.new_stock is not None else None,
    }


def _order_request_doc(o: OrderRequest) -> dict:
    return {
        "_id": str(o.pk),
        "id": o.pk,
        "invoiceNo": o.invoice_no,
        "transferNo": o.transfer_no,
        "type": o.type,
        "outlet": o.outlet.name,
        "date": o.date,
        "status": _compat_order_status(o.status),
        "asm": o.asm,
        "rsm": o.rsm,
        "zone": o.zone,
        "name": o.user_name or (o.user.first_name if o.user_id else ""),
        "user": o.user_name or (o.user.first_name if o.user_id else ""),
        "userID": str(o.user_id) if o.user_id else "",
        "partyName": o.party_name,
        "createdAt": o.created_at.isoformat() if o.created_at else "",
        "items": [_order_request_item_doc(i, o.type) for i in o.items.all()],
    }


def _order_requests_queryset(request):
    qs = OrderRequest.objects.select_related("outlet", "user").prefetch_related(
        "items__product",
        "items__from_product",
        "items__to_product",
    )

    outlet = request.query_params.get("outlet")
    if not outlet or outlet == "all":
        try:
            header_user = json.loads(request.headers.get("wms-user", "{}"))
        except json.JSONDecodeError:
            header_user = {}
        outlet = header_user.get("outlet") or ""
    if outlet and outlet != "all":
        qs = qs.filter(outlet__name=outlet)

    status = request.query_params.get("status")
    if status and status != "all":
        if status in ("completed", "confirmed"):
            qs = qs.filter(status=OrderRequest.Status.CONFIRMED)
        else:
            qs = qs.filter(status=status)

    req_type = request.query_params.get("type")
    if req_type and req_type != "all":
        qs = qs.filter(type=req_type)

    start_date = _parse_query_date(request.query_params.get("startDate"))
    end_date = _parse_query_date(request.query_params.get("endDate"))
    month = request.query_params.get("month")
    if month:
        try:
            y, m = map(int, str(month).split("-")[:2])
            last_day = monthrange(y, m)[1]
            qs = qs.filter(date__gte=date(y, m, 1), date__lte=date(y, m, last_day))
        except (ValueError, TypeError):
            pass
    elif start_date or end_date:
        if start_date:
            qs = qs.filter(date__gte=start_date)
        if end_date:
            qs = qs.filter(date__lte=end_date)
    elif month is None and start_date is None and end_date is None:
        today = timezone.localdate()
        last_day = monthrange(today.year, today.month)[1]
        qs = qs.filter(date__gte=today.replace(day=1), date__lte=today.replace(day=last_day))

    invoice_no = request.query_params.get("invoiceNo")
    if invoice_no:
        qs = qs.filter(
            Q(invoice_no__icontains=invoice_no) | Q(transfer_no__icontains=invoice_no)
        )

    return qs.order_by("-date", "-created_at")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def order_requests(request):
    try:
        qs = _order_requests_queryset(request)
        return Response({"success": True, "data": [_order_request_doc(o) for o in qs]})
    except Exception as exc:
        return Response(
            {"success": False, "message": str(exc)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def order_request_detail(request, pk):
    order = get_object_or_404(OrderRequest, pk=pk)
    if request.method == "DELETE":
        order.delete()
        return Response({"success": True})
    if "status" in request.data:
        OrderRequestService.set_status(order, request.data["status"])
    return Response({"success": True, "status": _compat_order_status(order.status)})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def order_request_items(request, pk):
    order = get_object_or_404(OrderRequest, pk=pk)
    order_date = _parse_query_date(request.data.get("date"))
    OrderRequestService.replace_items(order, request.data.get("items") or [], date=order_date)
    return Response({"success": True})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def stock_transactions(request):
    if request.method == "GET":
        qs = StockTransaction.objects.select_related("product", "outlet")[:500]
        return Response(
            [
                {
                    "_id": str(t.pk),
                    "barcode": t.product.barcode,
                    "outlet": t.outlet.name,
                    "type": t.type,
                    "quantity": float(t.quantity),
                    "date": t.date,
                    "invoiceNo": t.invoice_no,
                    "dp": float(t.dp),
                    "tp": float(t.tp),
                    "user": t.user_name,
                    "asm": t.asm,
                    "rsm": t.rsm,
                    "zone": t.zone,
                    "partyName": t.party_name,
                }
                for t in qs
            ]
        )
    data = request.data
    product = ProductRepository.get_by_barcode_or_raise(data.get("barcode"))
    outlet = OutletRepository.get_by_name_or_raise(data.get("outlet"))
    txn_date = _parse_query_date(data.get("date"))
    t = StockTransaction.objects.create(
        product=product,
        outlet=outlet,
        type=data.get("type") or "primary",
        quantity=_d(data.get("quantity", 0)),
        date=txn_date,
        invoice_no=data.get("invoiceNo") or "",
        dp=_d(data.get("dp", 0)),
        tp=_d(data.get("tp", 0)),
        user_name=data.get("user") or "",
        user=request.user if request.user.is_authenticated else None,
        asm=data.get("asm") or "",
        rsm=data.get("rsm") or "",
        zone=data.get("zone") or "",
        party_name=data.get("partyName") or "",
    )
    return Response({"_id": str(t.pk)}, status=201)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def stock_transactions_invoice(request, invoice_no):
    if request.method == "DELETE":
        n = InvoiceService.delete_invoice(invoice_no)
        return Response({"deleted": n, "success": True})
    InvoiceService.update_invoice(
        invoice_no,
        date=request.data.get("date"),
        type=request.data.get("type"),
        party_name=request.data.get("partyName"),
        items=request.data.get("items") or [],
    )
    return Response({"success": True})


# ---------- reports (subset) ----------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_stock_movement(request):
    from apps.compat.views.legacy_extra import _parse_query_date
    start = _parse_query_date(request.query_params.get("startDate") or request.query_params.get("start_date"))
    end = _parse_query_date(request.query_params.get("endDate") or request.query_params.get("end_date"))
    data = ReportService.stock_movement(
        outlet_name=request.query_params.get("outlet"),
        start_date=start,
        end_date=end,
    )
    return Response({"success": True, "data": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_area_stock_movement(request):
    from apps.compat.views.legacy_extra import _parse_query_date
    start = _parse_query_date(request.query_params.get("startDate") or request.query_params.get("start_date"))
    end = _parse_query_date(request.query_params.get("endDate") or request.query_params.get("end_date"))
    data = ReportService.area_stock_movement(
        area_type=request.query_params.get("areaType") or request.query_params.get("area_type"),
        area_value=request.query_params.get("areaValue") or request.query_params.get("area_value"),
        start_date=start,
        end_date=end,
        include_details=request.query_params.get("includeDetails") == "true",
    )
    return Response({"success": True, "data": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_area_options(request):
    return Response({"success": True, "data": ReportService.area_options(), **ReportService.area_options()})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_financial_movement(request):
    from apps.compat.views.legacy_extra import (
        _financial_movement_data,
        _opening_due_before,
        _parse_query_date,
    )

    outlet_name = request.query_params.get("outlet")
    start = _parse_query_date(
        request.query_params.get("startDate") or request.query_params.get("start_date")
    )
    end = _parse_query_date(
        request.query_params.get("endDate") or request.query_params.get("end_date")
    )
    if not start or not end:
        return Response(
            {"success": False, "message": "startDate and endDate are required"},
            status=400,
        )

    filters = {"date__gte": start, "date__lte": end}
    opening_due = 0.0
    if outlet_name:
        outlet = Outlet.objects.filter(name=outlet_name).first()
        if outlet is None:
            return Response({"success": False, "message": "Outlet not found"}, status=404)
        filters["outlet"] = outlet
        opening_due = _opening_due_before(outlet_name=outlet_name, before_date=start)
    else:
        for key in ("asm", "rsm", "zone"):
            if val := request.query_params.get(key.upper()) or request.query_params.get(key):
                filters[key] = val

    data = _financial_movement_data(filters=filters, opening_due=opening_due)
    return Response({"success": True, "data": data})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def money_transfer(request):
    data = request.data
    outlet = OutletRepository.get_by_name_or_raise(data.get("outlet"))
    transfer_date = _parse_query_date(data.get("date"))
    mt = MoneyTransaction.objects.create(
        outlet=outlet,
        user=request.user if request.user.is_authenticated else None,
        so=data.get("SO") or data.get("so") or "",
        amount=_d(data.get("amount", 0)),
        type=data.get("type") or "payment",
        payment_mode=data.get("paymentMode") or "",
        bank=data.get("bank") or "",
        image_url=data.get("imageUrl") or "",
        date=transfer_date,
        created_by=data.get("createdBy") or "",
        asm=data.get("asm") or "",
        rsm=data.get("rsm") or "",
        zone=data.get("zone") or "",
    )
    return Response({"_id": str(mt.pk), "success": True}, status=201)


# ---------- sales reports (basic) ----------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_brand_wise(request):
    qs = SaleLine.objects.all()
    month = request.query_params.get("month")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    data = list(
        qs.values("brand_name").annotate(
            total_quantity=Sum("quantity"), total_mrp=Sum("mrp"), total_tp=Sum("tp")
        )
    )
    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_category_wise(request):
    qs = SaleLine.objects.all()
    month = request.query_params.get("month")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    data = list(
        qs.values("category_name").annotate(
            total_quantity=Sum("quantity"), total_mrp=Sum("mrp"), total_tp=Sum("tp")
        )
    )
    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_product_wise(request):
    qs = SaleLine.objects.select_related("product")
    month = request.query_params.get("month")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    data = list(
        qs.values("product__barcode", "product__name").annotate(
            total_quantity=Sum("quantity"), total_mrp=Sum("mrp"), total_tp=Sum("tp")
        )
    )
    return Response(data)


# ---------- targets / tdda thin ----------

def _group_user_targets(qs, *, year=None, month=None):
    grouped = defaultdict(lambda: {"targets": []})
    for t in qs.select_related("user"):
        if year and t.year != int(year):
            continue
        if month and t.month != int(month):
            continue
        key = str(t.user_id)
        g = grouped[key]
        g["_id"] = key
        g["userID"] = key
        g["userName"] = t.user.first_name or t.user.username
        g["userNumber"] = t.user.phone_number
        g["userZone"] = t.user.zone
        g["targets"].append(
            {"year": t.year, "month": t.month, "tp": float(t.tp), "dp": float(t.dp)}
        )
    return [g for g in grouped.values() if g["targets"]]


def _save_user_target(raw: dict) -> UserTarget:
    t, _ = UserTarget.objects.update_or_create(
        user_id=raw.get("userID") or raw.get("user"),
        year=raw.get("year"),
        month=raw.get("month"),
        defaults={"tp": _d(raw.get("tp", 0)), "dp": _d(raw.get("dp", 0))},
    )
    return t


@api_view(["GET", "POST", "PUT"])
@permission_classes([IsAuthenticated])
def targets(request):
    if request.method == "GET":
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        user_id = request.query_params.get("userID")
        qs = UserTarget.objects.all()
        if user_id:
            qs = qs.filter(user_id=user_id)
        return Response(_group_user_targets(qs, year=year, month=month))
    if request.method == "PUT":
        _save_user_target(request.data)
        return Response({"message": "Target updated successfully", "modifiedCount": 1})
    nested = request.data.get("targets")
    if nested:
        for raw in nested:
            raw = {**raw, "year": raw.get("year", request.data.get("year")), "month": raw.get("month", request.data.get("month"))}
            _save_user_target(raw)
        return Response({"message": "Targets saved"}, status=201)
    t = _save_user_target(request.data)
    return Response({"_id": str(t.pk)}, status=201)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def order_request_invoice_delete(request, invoice_no):
    n, _ = OrderRequest.objects.filter(invoice_no=invoice_no).delete()
    return Response({"success": True, "deleted": n})


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return Response({"message": "Warehouse API running", "backend": "django"})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def tdda_list(request):
    if request.method == "GET":
        return Response(
            [
                {
                    "_id": str(r.pk),
                    "userId": str(r.user_id),
                    "month": r.month,
                    "dailyExpense": {
                        "totalExpense": float(r.total_expense),
                        "items": [
                            {
                                "title": i.title,
                                "amount": float(i.amount),
                                "date": i.date,
                                "note": i.note,
                            }
                            for i in r.items.all()
                        ],
                    },
                    "notes": r.notes,
                }
                for r in TddaRecord.objects.prefetch_related("items")
            ]
        )
    r = TddaRecord.objects.create(
        user_id=request.data.get("userId") or request.user.pk,
        month=request.data.get("month"),
        notes=request.data.get("notes") or "",
        total_expense=_d((request.data.get("dailyExpense") or {}).get("totalExpense", 0)),
    )
    for item in (request.data.get("dailyExpense") or {}).get("items") or []:
        TddaExpenseItem.objects.create(
            record=r,
            title=item.get("title") or "",
            amount=_d(item.get("amount", 0)),
            date=item.get("date"),
            note=item.get("note") or "",
        )
    return Response({"_id": str(r.pk)}, status=201)
