"""Additional Node-compatible endpoints."""

from __future__ import annotations

import calendar
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice
from apps.compat.shapes import node_user
from apps.finance.models import MoneyTransaction
from apps.inventory.models import OrderRequest, OutletStock, StockTransaction
from apps.inventory.repositories.stock import OutletRepository, ProductRepository
from apps.inventory.services.reports import ReportService
from apps.inventory.services.stock import _d
from apps.outlets.models import Outlet
from apps.outlets.services.outlet import OutletService
from apps.sales.models import Sale, SaleLine
from apps.sales.services.sale import SaleService
from apps.targets.models import BrandTarget, CategoryTarget, UserTarget
from apps.tdda.models import TddaExpenseItem, TddaRecord
from apps.users.models import User


def _sale_doc(sale: Sale) -> dict:
    return {
        "_id": str(sale.pk),
        "id": sale.pk,
        "user": str(sale.user_id) if sale.user_id else "",
        "so": sale.so,
        "asm": sale.asm,
        "rsm": sale.rsm,
        "som": sale.som,
        "zone": sale.zone,
        "outlet": sale.outlet.name if sale.outlet_id else "",
        "route": sale.route,
        "memo": sale.memo,
        "sale_date": str(sale.sale_date) if sale.sale_date else "",
        "total_tp": float(sale.total_tp),
        "total_dp": float(sale.total_dp),
        "total_mrp": float(sale.total_mrp),
        "customer": sale.customer,
        "products": [
            {
                "barcode": line.product.barcode,
                "name": line.product.name,
                "quantity": float(line.quantity),
                "tp": float(line.tp),
                "dp": float(line.dp),
                "mrp": float(line.mrp),
                "brand": line.brand_name,
                "category": line.category_name,
            }
            for line in sale.lines.select_related("product")
        ],
    }


def _category_targets_doc(user_id, year=None, month=None):
    qs = CategoryTarget.objects.filter(user_id=user_id).select_related("category", "user")
    if year:
        qs = qs.filter(year=int(year))
    if month:
        qs = qs.filter(month=int(month))
    if not qs.exists():
        return None
    user = qs.first().user
    by_ym = defaultdict(list)
    for t in qs:
        by_ym[(t.year, t.month)].append(
            {"category": t.category.name, "target": float(t.target)}
        )
    targets = [
        {"year": y, "month": m, "targets": items}
        for (y, m), items in sorted(by_ym.items())
    ]
    return {"_id": str(user_id), "userID": str(user_id), "targets": targets, "userName": user.first_name}


def _brand_targets_doc(user_id, year=None, month=None):
    qs = BrandTarget.objects.filter(user_id=user_id).select_related("brand", "user")
    if year:
        qs = qs.filter(year=int(year))
    if month:
        qs = qs.filter(month=int(month))
    if not qs.exists():
        return None
    user = qs.first().user
    by_ym = defaultdict(list)
    for t in qs:
        by_ym[(t.year, t.month)].append({"brand": t.brand.name, "target": float(t.target)})
    targets = [
        {"year": y, "month": m, "targets": items}
        for (y, m), items in sorted(by_ym.items())
    ]
    return {"_id": str(user_id), "userID": str(user_id), "targets": targets, "userName": user.first_name}


def _month_range(month: str | None, start_date: str | None, end_date: str | None):
    if start_date and end_date:
        return _parse_query_date(start_date), _parse_query_date(end_date)
    if month:
        y, m = map(int, month.split("-")[:2])
        last = calendar.monthrange(y, m)[1]
        return date(y, m, 1), date(y, m, last)
    return None, None


def _parse_query_date(value: str | None):
    if not value:
        return None
    s = str(value).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            pass
    return s


# ---------- sales ----------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_reports_list(request):
    month = request.query_params.get("month")
    qs = Sale.objects.select_related("outlet", "user").prefetch_related("lines__product")
    if month:
        qs = qs.filter(sale_date__startswith=month)
    return Response([_sale_doc(s) for s in qs])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_reports_user(request, user_id):
    month = request.query_params.get("month")
    start_date = request.query_params.get("startDate") or request.query_params.get("start_date")
    end_date = request.query_params.get("endDate") or request.query_params.get("end_date")
    if not str(user_id).isdigit():
        return Response([])
    qs = Sale.objects.filter(user_id=user_id).select_related("outlet").prefetch_related("lines__product")
    if start_date and end_date:
        qs = qs.filter(
            sale_date__gte=_parse_query_date(start_date),
            sale_date__lte=_parse_query_date(end_date),
        )
    elif month:
        qs = qs.filter(sale_date__startswith=month)
    return Response([_sale_doc(s) for s in qs])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_sale_report(request):
    data = request.data
    outlet = OutletRepository.get_by_name_or_raise(data.get("outlet"))
    user = User.objects.filter(pk=data.get("user")).first() or request.user
    products = data.get("products") or []
    lines = []
    for p in products:
        product = ProductRepository.get_by_barcode_or_raise(p.get("barcode"))
        lines.append(
            {
                "product": product,
                "quantity": p.get("quantity", 0),
                "tp": p.get("tp", 0),
                "dp": p.get("dp", 0),
                "mrp": p.get("mrp", 0),
            }
        )
    customer = data.get("customer", "")
    if isinstance(customer, dict):
        customer = customer.get("name") or customer.get("phone") or ""
    SaleService.create(
        outlet=outlet,
        user=user,
        so=data.get("so", ""),
        asm=data.get("asm", ""),
        rsm=data.get("rsm", ""),
        som=data.get("som", ""),
        zone=data.get("zone", ""),
        route=data.get("route", ""),
        memo=data.get("memo", ""),
        sale_date=_parse_query_date(data.get("sale_date")) or timezone.localdate(),
        total_tp=_d(data.get("total_tp") or 0),
        total_dp=_d(data.get("total_dp") or 0),
        total_mrp=_d(data.get("total_mrp") or 0),
        customer=customer,
        lines_data=lines,
    )
    return Response({"message": "Outlet stock and sales report updated successfully"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_sales_report(request, report_id):
    sale = get_object_or_404(Sale, pk=report_id)
    data = request.data
    lines = []
    for p in data.get("products") or []:
        product = ProductRepository.get_by_barcode_or_raise(p.get("barcode"))
        lines.append(
            {
                "product": product,
                "quantity": p.get("quantity", 0),
                "tp": p.get("tp", 0),
                "dp": p.get("dp", 0),
                "mrp": p.get("mrp", 0),
            }
        )
    SaleService.update(
        sale,
        lines_data=lines if lines else None,
        so=data.get("so", sale.so),
        asm=data.get("asm", sale.asm),
        zone=data.get("zone", sale.zone),
    )
    return Response({"message": "Updated", "sale": _sale_doc(sale)})


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_sales_report(request, report_id):
    sale = get_object_or_404(Sale, pk=report_id)
    SaleService.delete(sale)
    return Response({"message": "Deleted"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_brand_outlet_details(request):
    qs = SaleLine.objects.select_related("sale__outlet")
    month = request.query_params.get("month")
    brand = request.query_params.get("brand")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    if brand:
        qs = qs.filter(brand_name=brand)
    return Response(
        list(
            qs.values("sale__outlet__name")
            .annotate(total_quantity=Sum("quantity"), total_tp=Sum("tp"))
            .order_by("sale__outlet__name")
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_category_outlet_details(request):
    qs = SaleLine.objects.select_related("sale__outlet")
    month = request.query_params.get("month")
    category = request.query_params.get("category")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    if category:
        qs = qs.filter(category_name=category)
    return Response(
        list(
            qs.values("sale__outlet__name")
            .annotate(total_quantity=Sum("quantity"), total_tp=Sum("tp"))
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_product_outlet_details(request):
    qs = SaleLine.objects.select_related("sale__outlet", "product")
    month = request.query_params.get("month")
    barcode = request.query_params.get("barcode")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    if barcode:
        qs = qs.filter(product__barcode=barcode)
    return Response(
        list(
            qs.values("sale__outlet__name", "product__barcode", "product__name")
            .annotate(total_quantity=Sum("quantity"), total_tp=Sum("tp"))
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sales_category_detail(request, category):
    qs = SaleLine.objects.filter(category_name=category).select_related("product", "sale__outlet")
    month = request.query_params.get("month")
    if month:
        qs = qs.filter(sale__sale_date__startswith=month)
    return Response(
        list(
            qs.values("product__barcode", "product__name", "sale__outlet__name")
            .annotate(total_quantity=Sum("quantity"), total_tp=Sum("tp"))
        )
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def daily_sales(request):
    month = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
    qs = (
        Sale.objects.filter(sale_date__startswith=month)
        .values("sale_date")
        .annotate(total_tp=Sum("total_tp"), total_mrp=Sum("total_mrp"))
        .order_by("sale_date")
    )
    return Response(
        {
            "month": month,
            "sales": [
                {
                    "date": str(row["sale_date"]),
                    "total_tp": float(row["total_tp"] or 0),
                    "total_mrp": float(row["total_mrp"] or 0),
                }
                for row in qs
            ],
        }
    )


# ---------- targets (nested) ----------

def _targets_bulk_response(request):
    items = request.data.get("targets") or request.data.get("items") or []
    for raw in items:
        UserTarget.objects.update_or_create(
            user_id=raw.get("userID") or raw.get("user"),
            year=raw.get("year") or request.data.get("year"),
            month=raw.get("month") or request.data.get("month"),
            defaults={"tp": _d(raw.get("tp", 0)), "dp": _d(raw.get("dp", 0))},
        )
    return Response({"message": "Bulk update successful", "modifiedCount": len(items)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def targets_bulk(request):
    return _targets_bulk_response(request)


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def targets_bulk_update(request):
    return _targets_bulk_response(request)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def targets_zone_wise(request):
    year = request.query_params.get("year")
    month = request.query_params.get("month")
    qs = UserTarget.objects.select_related("user")
    if year:
        qs = qs.filter(year=int(year))
    if month:
        qs = qs.filter(month=int(month))
    rows = {}
    for t in qs:
        zone = t.user.zone or ""
        rows.setdefault(zone, {"zone": zone, "tp": 0.0, "dp": 0.0})
        rows[zone]["tp"] += float(t.tp)
        rows[zone]["dp"] += float(t.dp)
    return Response(list(rows.values()))


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def category_targets(request):
    if request.method == "GET":
        user_id = request.query_params.get("userID")
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        user_ids = (
            [u.strip() for u in user_id.split(",")]
            if user_id and "," in user_id
            else ([user_id] if user_id else [])
        )
        if user_ids:
            docs = [d for uid in user_ids if (d := _category_targets_doc(uid, year, month))]
            return Response(docs)
        docs = []
        for uid in CategoryTarget.objects.values_list("user_id", flat=True).distinct():
            if d := _category_targets_doc(uid, year, month):
                docs.append(d)
        return Response(docs)
    if request.method == "DELETE":
        CategoryTarget.objects.filter(
            user_id=request.data.get("userID"),
            year=request.data.get("year"),
            month=request.data.get("month"),
        ).delete()
        return Response({"message": "Deleted"})
    data = request.data
    user_id = data.get("userID")
    year, month = int(data.get("year")), int(data.get("month"))
    for item in data.get("targets") or []:
        cat, _ = Category.objects.get_or_create(name=item.get("category"))
        CategoryTarget.objects.update_or_create(
            user_id=user_id,
            year=year,
            month=month,
            category=cat,
            defaults={"target": _d(item.get("target", 0))},
        )
    return Response({"message": "Targets saved"})


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def brand_targets(request):
    if request.method == "GET":
        user_id = request.query_params.get("userID")
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        if user_id:
            doc = _brand_targets_doc(user_id, year, month)
            return Response([doc] if doc else [])
        docs = []
        for uid in BrandTarget.objects.values_list("user_id", flat=True).distinct():
            if d := _brand_targets_doc(uid, year, month):
                docs.append(d)
        return Response(docs)
    if request.method == "DELETE":
        BrandTarget.objects.filter(
            user_id=request.data.get("userID"),
            year=request.data.get("year"),
            month=request.data.get("month"),
        ).delete()
        return Response({"message": "Deleted"})
    data = request.data
    user_id = data.get("userID")
    year, month = int(data.get("year")), int(data.get("month"))
    for item in data.get("targets") or []:
        brand, _ = Brand.objects.get_or_create(name=item.get("brand"))
        BrandTarget.objects.update_or_create(
            user_id=user_id,
            year=year,
            month=month,
            brand=brand,
            defaults={"target": _d(item.get("target", 0))},
        )
    return Response({"message": "Targets saved"})


# ---------- reports extra ----------


def _empty_user_stock_movement():
    return {
        "primary": {"qty": 0.0, "dp": 0.0, "tp": 0.0, "stocks": []},
        "secondary": {"qty": 0.0, "dp": 0.0, "tp": 0.0, "sales": []},
        "return": {"qty": 0.0, "dp": 0.0, "tp": 0.0, "returns": []},
        "marketReturn": {"qty": 0.0, "dp": 0.0, "tp": 0.0, "transfers": []},
        "officeReturn": {"qty": 0.0, "dp": 0.0, "tp": 0.0, "transfers": []},
    }


def _stock_movement_user_data(user_id: str, start_date, end_date) -> list[dict]:
    txns = StockTransaction.objects.filter(
        user_id=user_id,
        date__gte=start_date,
        date__lte=end_date,
    ).select_related("product", "product__brand", "product__category")

    movement: dict[str, dict] = {}
    product_map: dict[str, Product] = {}
    for t in txns:
        product = t.product
        barcode = product.barcode
        product_map[barcode] = product
        mov = movement.setdefault(barcode, _empty_user_stock_movement())
        type_key = t.type.lower().replace(" ", "")
        q = float(t.quantity)
        dp = float(t.dp or product.dp or 0)
        tp = float(t.tp or product.tp or 0)

        if type_key == "primary":
            bucket = mov["primary"]
            bucket["qty"] += q
            bucket["dp"] += q * dp
            bucket["tp"] += q * tp
            bucket["stocks"].append(
                {
                    "productName": product.name or "Unknown",
                    "quantity": q,
                    "date": t.date.isoformat() if t.date else "",
                    "invoice": t.invoice_no or "N/A",
                }
            )
        elif type_key == "secondary":
            bucket = mov["secondary"]
            bucket["qty"] += q
            bucket["dp"] += q * dp
            bucket["tp"] += q * tp
            bucket["sales"].append(
                {
                    "partyName": t.party_name or "Unknown",
                    "quantity": q,
                    "date": t.date.isoformat() if t.date else "",
                    "invoice": t.invoice_no or "N/A",
                }
            )
        elif type_key == "return":
            bucket = mov["return"]
            bucket["qty"] += q
            bucket["dp"] += q * dp
            bucket["tp"] += q * tp
            bucket["returns"].append(
                {
                    "partyName": t.party_name or "Unknown",
                    "quantity": q,
                    "date": t.date.isoformat() if t.date else "",
                    "invoice": t.invoice_no or "N/A",
                }
            )
        elif type_key == "marketreturn":
            bucket = mov["marketReturn"]
            bucket["qty"] += q
            bucket["dp"] += q * dp
            bucket["tp"] += q * tp
            bucket["transfers"].append(
                {
                    "source": t.transferred_from or "Unknown",
                    "quantity": q,
                    "date": t.date.isoformat() if t.date else "",
                }
            )
        elif type_key == "officereturn":
            bucket = mov["officeReturn"]
            bucket["qty"] += q
            bucket["dp"] += q * dp
            bucket["tp"] += q * tp
            bucket["transfers"].append(
                {
                    "destination": t.transferred_to or "Unknown",
                    "quantity": q,
                    "date": t.date.isoformat() if t.date else "",
                }
            )

    report_data = []
    for barcode, mov in movement.items():
        product = product_map.get(barcode)
        report_data.append(
            {
                "barcode": barcode,
                "productName": product.name if product else "Unknown",
                "category": product.category.name if product and product.category_id else barcode,
                "brand": product.brand.name if product and product.brand_id else "Unbranded",
                "priceDP": float(product.dp) if product else 0.0,
                "priceTP": float(product.tp) if product else 0.0,
                "primary": mov["primary"]["qty"],
                "primaryValueDP": mov["primary"]["dp"],
                "primaryValueTP": mov["primary"]["tp"],
                "primaryStocks": mov["primary"]["stocks"],
                "secondary": mov["secondary"]["qty"],
                "secondaryValueDP": mov["secondary"]["dp"],
                "secondaryValueTP": mov["secondary"]["tp"],
                "secondarySales": mov["secondary"]["sales"],
                "return": mov["return"]["qty"],
                "returnValueDP": mov["return"]["dp"],
                "returnValueTP": mov["return"]["tp"],
                "returnReturns": mov["return"]["returns"],
                "marketReturn": mov["marketReturn"]["qty"],
                "marketReturnValueDP": mov["marketReturn"]["dp"],
                "marketReturnValueTP": mov["marketReturn"]["tp"],
                "marketReturnTransfers": mov["marketReturn"]["transfers"],
                "officeReturn": mov["officeReturn"]["qty"],
                "officeReturnValueDP": mov["officeReturn"]["dp"],
                "officeReturnValueTP": mov["officeReturn"]["tp"],
                "officeReturnTransfers": mov["officeReturn"]["transfers"],
            }
        )
    report_data.sort(key=lambda row: row["productName"])
    return report_data


def _opening_due_before(*, outlet_name: str, before_date) -> float:
    outlet = Outlet.objects.filter(name=outlet_name).first()
    if outlet is None:
        return 0.0
    net_change = Decimal("0")
    for t in MoneyTransaction.objects.filter(outlet=outlet, date__lt=before_date):
        if t.type == "primary":
            net_change += _d(t.amount)
        elif t.type in ("payment", "office return"):
            net_change -= _d(t.amount)
    return float(_d(outlet.opening_due) + net_change)


def _money_transaction_row(txn: MoneyTransaction) -> dict:
    return {
        "_id": str(txn.pk),
        "outlet": txn.outlet.name,
        "type": txn.type,
        "amount": float(txn.amount),
        "date": txn.date.isoformat() if txn.date else "",
        "createdBy": txn.created_by or "",
        "SO": txn.so or "",
        "remarks": "",
    }


def _financial_movement_data(*, filters: dict, opening_due: float) -> dict:
    qs = MoneyTransaction.objects.filter(**filters).select_related("outlet")
    movement = {"primary": 0.0, "payment": 0.0, "officeReturn": 0.0}
    transactions = []
    for t in qs:
        amount = float(t.amount)
        if t.type == "primary":
            movement["primary"] += amount
        elif t.type == "payment":
            movement["payment"] += amount
        elif t.type == "office return":
            movement["officeReturn"] += amount
        transactions.append(_money_transaction_row(t))
    closing_due = opening_due + movement["primary"] - movement["payment"] - movement["officeReturn"]
    return {
        "openingDue": opening_due,
        "primary": movement["primary"],
        "payment": movement["payment"],
        "officeReturn": movement["officeReturn"],
        "closingDue": closing_due,
        "transactions": transactions,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_stock_movement_user(request):
    user_id = str(request.query_params.get("userID") or "").strip()
    start_date = _parse_query_date(
        request.query_params.get("startDate") or request.query_params.get("start_date")
    )
    end_date = _parse_query_date(
        request.query_params.get("endDate") or request.query_params.get("end_date")
    )
    if not user_id or not start_date or not end_date:
        return Response(
            {"success": False, "message": "userID, startDate and endDate are required"},
            status=400,
        )
    data = _stock_movement_user_data(user_id, start_date, end_date)
    return Response({"success": True, "data": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_opening_stocks(request):
    outlet = request.query_params.get("outlet")
    before = _parse_query_date(request.query_params.get("beforeDate") or request.query_params.get("before_date"))
    if outlet and before:
        data = ReportService.calculated_opening(outlet_name=outlet, end_date=before)
        return Response({"success": True, "data": data})
    qs = OutletStock.objects.select_related("product", "outlet")
    if outlet:
        qs = qs.filter(outlet__name=outlet)
    return Response(
        {
            "success": True,
            "data": [
                {
                    "barcode": r.product.barcode,
                    "name": r.product.name,
                    "outlet": r.outlet.name,
                    "openingStock": float(r.opening_stock),
                    "openingStockValueDP": float(r.opening_stock_value_dp),
                    "openingStockValueTP": float(r.opening_stock_value_tp),
                }
                for r in qs
            ],
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def calculated_opening_stocks(request):
    outlet = request.query_params.get("outlet")
    end_date = _parse_query_date(request.query_params.get("endDate"))
    if not outlet or not end_date:
        return Response({"success": False, "message": "Outlet and endDate are required"}, status=400)
    data = ReportService.calculated_opening(outlet_name=outlet, end_date=end_date)
    return Response({"success": True, "outlet": outlet, "asOfDate": end_date, "data": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_area_financial_movement(request):
    area_type = request.query_params.get("areaType") or request.query_params.get("area_type")
    area_value = request.query_params.get("areaValue") or request.query_params.get("area_value")
    start_date = _parse_query_date(
        request.query_params.get("startDate") or request.query_params.get("start_date")
    )
    end_date = _parse_query_date(
        request.query_params.get("endDate") or request.query_params.get("end_date")
    )
    if not all([area_type, area_value, start_date, end_date]):
        return Response(
            {"success": False, "message": "All parameters are required"},
            status=400,
        )

    field_map = {"ASM": "asm", "RSM": "rsm", "Zone": "zone", "SOM": "som"}
    field = field_map.get(area_type)
    if not field:
        return Response({"success": False, "message": "Invalid areaType parameter"}, status=400)

    outlets = list(
        MoneyTransaction.objects.filter(**{field: area_value})
        .values_list("outlet__name", flat=True)
        .distinct()
    )
    if not outlets:
        return Response({"success": True, "data": []})

    total_opening_due = sum(
        _opening_due_before(outlet_name=outlet, before_date=start_date) for outlet in outlets
    )
    data = _financial_movement_data(
        filters={field: area_value, "date__gte": start_date, "date__lte": end_date},
        opening_due=total_opening_due,
    )
    data["outletCount"] = len(outlets)
    return Response({"success": True, "data": data})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_opening_due(request):
    qs = Outlet.objects.all()
    if name := request.query_params.get("outlet"):
        qs = qs.filter(name=name)
    return Response(
        [
            {
                "outlet": o.name,
                "opening_due": float(o.opening_due),
                "current_due": float(o.current_due),
            }
            for o in qs
        ]
    )


def _detailed_stock_transactions_response(request):
    qs = StockTransaction.objects.select_related("product", "outlet")
    start_date = _parse_query_date(request.query_params.get("startDate"))
    end_date = _parse_query_date(request.query_params.get("endDate"))
    outlet = request.query_params.get("outlet")
    req_type = request.query_params.get("type")
    if outlet:
        qs = qs.filter(outlet__name=outlet)
    if req_type:
        qs = qs.filter(type=req_type)
    if start_date:
        qs = qs.filter(date__gte=start_date)
    if end_date:
        qs = qs.filter(date__lte=end_date)
    return Response(
        {
            "success": True,
            "data": [
                {
                    "_id": str(t.pk),
                    "barcode": t.product.barcode,
                    "productName": t.product.name,
                    "outlet": t.outlet.name,
                    "type": t.type,
                    "quantity": float(t.quantity),
                    "date": t.date,
                    "invoiceNo": t.invoice_no,
                    "dp": float(t.dp),
                    "tp": float(t.tp),
                    "partyName": t.party_name,
                    "user": t.user_name or (t.user.get_full_name() if t.user else ""),
                }
                for t in qs[:1000]
            ],
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def detailed_stock_transactions(request):
    return _detailed_stock_transactions_response(request)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_stock_transactions_report(request):
    return _detailed_stock_transactions_response(request)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_total_stock_movement(request):
    start_date = _parse_query_date(request.query_params.get("startDate"))
    end_date = _parse_query_date(request.query_params.get("endDate"))
    if not start_date or not end_date:
        return Response({"success": False, "message": "startDate and endDate are required"}, status=400)
    combined = {}
    for outlet in Outlet.objects.all():
        for row in ReportService.stock_movement(
            outlet_name=outlet.name, start_date=start_date, end_date=end_date
        ):
            c = combined.setdefault(
                row["barcode"],
                {
                    "barcode": row["barcode"],
                    "productName": row["productName"],
                    "totalOpeningStock": 0.0,
                    "totalPrimary": 0.0,
                    "totalSecondary": 0.0,
                    "totalClosingStock": 0.0,
                },
            )
            c["totalOpeningStock"] += float(row["openingStock"])
            c["totalPrimary"] += float(row["primary"])
            c["totalSecondary"] += float(row["secondary"])
            c["totalClosingStock"] += float(row["closing"])
    return Response({"success": True, "data": list(combined.values())})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_user_stock_movement(request):
    month = request.query_params.get("month")
    start_date = request.query_params.get("startDate")
    end_date = request.query_params.get("endDate")
    range_start, range_end = _month_range(month, start_date, end_date)
    if not range_start or not range_end:
        return Response(
            {"success": False, "message": "Provide either month or startDate/endDate"},
            status=400,
        )

    results = []
    for outlet in Outlet.objects.all():
        opening = ReportService.calculated_opening(outlet_name=outlet.name, end_date=range_start)
        opening_dp = sum(float(o.get("opening_stock_value_dp", 0)) for o in opening)
        opening_tp = sum(float(o.get("opening_stock_value_tp", 0)) for o in opening)

        txns = StockTransaction.objects.filter(
            outlet=outlet, date__gte=range_start, date__lte=range_end
        ).select_related("user")
        user_totals: dict[str, dict] = {}
        for t in txns:
            uid = str(t.user_id) if t.user_id else "unknown"
            bucket = user_totals.setdefault(
                uid,
                {
                    "primary": {"qty": 0.0, "valueDP": 0.0, "valueTP": 0.0},
                    "secondary": {"qty": 0.0, "valueDP": 0.0, "valueTP": 0.0},
                    "marketReturn": {"qty": 0.0, "valueDP": 0.0, "valueTP": 0.0},
                    "officeReturn": {"qty": 0.0, "valueDP": 0.0, "valueTP": 0.0},
                    "collection": {"amount": 0.0},
                },
            )
            q = float(t.quantity)
            dp = q * float(t.dp)
            tp = q * float(t.tp)
            key = t.type.lower().strip()
            if key == "primary":
                b = bucket["primary"]
            elif key == "secondary":
                b = bucket["secondary"]
            elif key == "market return":
                b = bucket["marketReturn"]
            elif key == "office return":
                b = bucket["officeReturn"]
            else:
                continue
            b["qty"] += q
            b["valueDP"] += dp
            b["valueTP"] += tp

        for c in MoneyTransaction.objects.filter(
            outlet=outlet, type="payment", date__gte=range_start, date__lte=range_end
        ):
            uid = str(c.user_id) if c.user_id else "unknown"
            user_totals.setdefault(uid, {"collection": {"amount": 0.0}})
            user_totals[uid].setdefault("collection", {"amount": 0.0})
            user_totals[uid]["collection"]["amount"] += float(c.amount)

        movement = ReportService.stock_movement(
            outlet_name=outlet.name, start_date=range_start, end_date=range_end
        )
        closing_dp = sum(float(r["closing"]) * float(r.get("dp", 0) or 0) for r in movement)
        closing_tp = sum(float(r["closing"]) * float(r.get("tp", 0) or 0) for r in movement)

        users = []
        for uid, totals in user_totals.items():
            u = User.objects.filter(pk=uid).first() if uid != "unknown" else None
            users.append(
                {
                    "userId": uid,
                    "name": (u.first_name if u else ""),
                    "zone": u.zone if u else "",
                    "role": u.role if u else "",
                    "asm": u.asm if u else "",
                    "rsm": u.rsm if u else "",
                    "som": u.som if u else "",
                    "primary": totals.get("primary", {}),
                    "secondary": totals.get("secondary", {}),
                    "marketReturn": totals.get("marketReturn", {}),
                    "officeReturn": totals.get("officeReturn", {}),
                    "collection": totals.get("collection", {"amount": 0.0}),
                }
            )

        results.append(
            {
                "outlet": outlet.name,
                "openingValueDP": opening_dp,
                "openingValueTP": opening_tp,
                "closingValueDP": closing_dp,
                "closingValueTP": closing_tp,
                "users": users,
            }
        )
    return Response({"success": True, "data": results})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_tdda_summary(request):
    month = request.query_params.get("month")
    if not month:
        return Response({"error": "Month parameter is required"}, status=400)
    tdda_map = {}
    for uid in TddaRecord.objects.filter(month=month).values_list("user_id", flat=True).distinct():
        total = (
            TddaRecord.objects.filter(user_id=uid, month=month).aggregate(t=Sum("total_expense"))["t"]
            or Decimal("0")
        )
        tdda_map[str(uid)] = float(total)
    return Response({"success": True, "data": tdda_map})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tdda_users(request):
    ids = TddaRecord.objects.values_list("user_id", flat=True).distinct()
    return Response([node_user(u) for u in User.objects.filter(id__in=ids)])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tdda_admin_report(request):
    qs = TddaRecord.objects.select_related("user")
    month = request.query_params.get("month")
    if month:
        qs = qs.filter(month=month)
    return Response(
        list(
            qs.values("user_id", "user__phone_number", "user__first_name", "month").annotate(
                total_expense=Sum("total_expense")
            )
        )
    )


@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def tdda_detail(request, pk):
    record = get_object_or_404(TddaRecord.objects.prefetch_related("items"), pk=pk)
    if request.method == "DELETE":
        record.delete()
        return Response({"message": "Deleted"})
    if request.method == "PUT":
        data = request.data
        record.notes = data.get("notes", record.notes)
        record.total_expense = _d((data.get("dailyExpense") or {}).get("totalExpense", record.total_expense))
        record.save()
        return Response({"message": "Updated"})
    return Response(
        {
            "_id": str(record.pk),
            "userId": str(record.user_id),
            "month": record.month,
            "dailyExpense": {
                "totalExpense": float(record.total_expense),
                "items": [
                    {
                        "title": i.title,
                        "amount": float(i.amount),
                        "date": i.date,
                        "note": i.note,
                    }
                    for i in record.items.all()
                ],
            },
            "notes": record.notes,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unique_outlets(request):
    return Response(sorted(Outlet.objects.values_list("name", flat=True)))


# ---------- catalog extras ----------

@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_outlet_barcode(request):
    old = request.data.get("oldBarcode") or request.data.get("old_barcode")
    new = request.data.get("newBarcode") or request.data.get("new_barcode")
    product = ProductRepository.get_by_barcode_or_raise(old)
    product.barcode = new
    product.save()
    return Response({"message": "Barcode updated"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_products_promo(request):
    from django.db.models import F

    n = Product.objects.update(promo_dp=F("dp"), promo_tp=F("tp"))
    return Response({"updated": n})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def remove_pricelevel_from_products(request):
    name = request.data.get("name") or request.data.get("priceLevel")
    pl = PriceLevel.objects.filter(name=name).first()
    if pl:
        ProductPrice.objects.filter(price_level=pl).delete()
    return Response({"message": "Removed"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_pricelevel_in_products(request):
    old = request.data.get("oldName") or request.data.get("old_name")
    new = request.data.get("newName") or request.data.get("new_name")
    pl = PriceLevel.objects.filter(name=old).first()
    if pl:
        pl.name = new
        pl.save()
    return Response({"message": "Updated"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_products_with_new_pricelevel(request):
    pl_name = request.data.get("name") or request.data.get("priceLevel")
    pl, _ = PriceLevel.objects.get_or_create(name=pl_name, defaults={"display_name": pl_name})
    mult = float(request.data.get("multiplier", 1))
    for p in Product.objects.all().iterator():
        ProductPrice.objects.update_or_create(
            product=p,
            price_level=pl,
            outlet_name="",
            defaults={
                "dp": float(p.dp) * mult,
                "tp": float(p.tp) * mult,
                "mrp": float(p.mrp) * mult,
            },
        )
    return Response({"message": "Updated"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def update_pricelist(request):
    levels = {"mt": 0.95, "shwapno": 0.92, "agora": 0.90}
    for name, mult in levels.items():
        pl, _ = PriceLevel.objects.get_or_create(name=name)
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
    return Response({"message": "Price list updated"})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def bulk_update_from_excel(request):
    updates = request.data.get("updates") or []
    modified = 0
    for u in updates:
        pk = u.get("_id") or u.get("id")
        fields = u.get("updateFields") or u.get("update_fields") or {}
        if pk and fields:
            allowed = {k: fields[k] for k in ("name", "dp", "tp", "mrp", "barcode") if k in fields}
            modified += Product.objects.filter(pk=pk).update(**allowed)
    price_updates = request.data.get("priceListUpdates") or []
    for pu in price_updates:
        product = Product.objects.filter(pk=pu.get("_id") or pu.get("id")).first()
        if not product:
            continue
        prices = pu.get("prices") or {}
        ProductPrice.objects.update_or_create(
            product=product,
            price_level=None,
            outlet_name=pu.get("outlet") or "",
            defaults={
                "dp": prices.get("dp", 0),
                "tp": prices.get("tp", 0),
                "mrp": prices.get("mrp", 0),
            },
        )
    return Response(
        {
            "message": "Bulk update from Excel completed",
            "modifiedCount": modified,
            "updatedPriceLists": len(price_updates),
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def categories_bulk_insert(request):
    names = request.data.get("categories") or request.data.get("names") or []
    created = 0
    for name in names:
        _, was_created = Category.objects.get_or_create(name=str(name).strip())
        if was_created:
            created += 1
    return Response({"message": "Categories inserted", "created": created})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def sync_brands(request):
    return Response({"message": "Brands synced", "updated": Product.objects.filter(brand__isnull=False).count()})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def reset_outlets_due(request):
    n = OutletService.reset_all_dues()
    return Response({"updated": n, "message": "Dues reset"})


@api_view(["POST"])
@permission_classes([AllowAny])
@parser_classes([MultiPartParser, FormParser])
def upload_image(request):
    f = request.FILES.get("file")
    if not f:
        return Response({"message": "Missing file"}, status=400)
    if not str(f.content_type or "").startswith("image/"):
        return Response({"message": "Only image files allowed"}, status=400)
    ext = Path(f.name).suffix or ".jpg"
    name = f"{uuid.uuid4().hex}{ext}"
    dest_dir = Path(settings.MEDIA_ROOT) / "avatars"
    dest_dir.mkdir(parents=True, exist_ok=True)
    with (dest_dir / name).open("wb") as out:
        for chunk in f.chunks():
            out.write(chunk)
    rel = f"{settings.MEDIA_URL}avatars/{name}"
    base = request.build_absolute_uri("/").rstrip("/")
    return Response({"secure_url": f"{base}{rel}"})
