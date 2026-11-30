from collections import defaultdict
from decimal import Decimal

from django.db.models import Q

from apps.catalog.models import Product
from apps.inventory.models import OutletStock, StockTransaction
from apps.inventory.services.stock import StockService, _d
from apps.outlets.models import Outlet, get_canonical_warehouses


MOVEMENT_DETAIL_FIELDS = (
    "primaryStocks", "secondarySales", "returnReturns", "marketReturnTransfers", "officeReturnTransfers",
)


class ReportService:
    @staticmethod
    def calculated_opening(*, outlet_name: str, end_date) -> list[dict]:
        outlet = Outlet.objects.filter(name=outlet_name).first()
        if outlet is None:
            return []

        stocks = {
            row.product_id: row
            for row in OutletStock.objects.filter(outlet=outlet).select_related("product")
        }
        net = defaultdict(
            lambda: {
                "primary": Decimal("0"),
                "secondary": Decimal("0"),
                "market_return": Decimal("0"),
                "office_return": Decimal("0"),
            }
        )
        txns = StockTransaction.objects.filter(outlet=outlet, date__lt=end_date)
        for t in txns:
            key = t.type.lower().strip()
            if key == "primary":
                net[t.product_id]["primary"] += _d(t.quantity)
            elif key == "secondary":
                net[t.product_id]["secondary"] += _d(t.quantity)
            elif key == "market return":
                net[t.product_id]["market_return"] += _d(t.quantity)
            elif key == "office return":
                net[t.product_id]["office_return"] += _d(t.quantity)

        rows = []
        for pid, stock in stocks.items():
            changes = net[pid]
            opening_qty = (
                _d(stock.opening_stock)
                + changes["primary"]
                + changes["market_return"]
                - changes["secondary"]
                - changes["office_return"]
            )
            unit_dp = (
                _d(stock.opening_stock_value_dp) / max(_d(stock.opening_stock), Decimal("1"))
            )
            unit_tp = (
                _d(stock.opening_stock_value_tp) / max(_d(stock.opening_stock), Decimal("1"))
            )
            rows.append(
                {
                    "barcode": stock.product.barcode,
                    "opening_stock": opening_qty,
                    "opening_stock_value_dp": opening_qty * unit_dp,
                    "opening_stock_value_tp": opening_qty * unit_tp,
                }
            )
        return rows

    @classmethod
    def stock_movement(
        cls, *, outlet_name: str, start_date, end_date
    ) -> list[dict]:
        outlet = Outlet.objects.filter(name=outlet_name).first()
        if outlet is None:
            return []

        opening_map = {
            r["barcode"]: r
            for r in cls.calculated_opening(outlet_name=outlet_name, end_date=start_date)
        }
        txns = StockTransaction.objects.filter(
            outlet=outlet, date__gte=start_date, date__lte=end_date
        ).select_related("product")

        buckets = defaultdict(
            lambda: defaultdict(lambda: {"qty": Decimal("0"), "dp": Decimal("0"), "tp": Decimal("0")})
        )
        detail_buckets = defaultdict(lambda: defaultdict(list))
        for t in txns:
            key = t.type.lower().replace(" ", "")
            b = buckets[t.product.barcode][key]
            b["qty"] += _d(t.quantity)
            b["dp"] += _d(t.quantity) * _d(t.dp)
            b["tp"] += _d(t.quantity) * _d(t.tp)
            detail_buckets[t.product.barcode][key].append({
                "date": t.date.isoformat() if t.date else "",
                "quantity": float(t.quantity),
                "invoice": t.invoice_no or "",
                "partyName": t.party_name or "",
                "productName": t.product.name if t.product_id else "",
                "outlet": outlet.name,
                "source": t.transferred_from or "",
                "destination": t.transferred_to or "",
            })

        barcodes = set(opening_map) | set(buckets)
        products = {
            p.barcode: p
            for p in Product.objects.filter(barcode__in=barcodes).select_related(
                "brand", "category"
            )
        }
        rows = []
        for barcode in barcodes:
            p = products.get(barcode)
            o = opening_map.get(
                barcode,
                {
                    "opening_stock": Decimal("0"),
                    "opening_stock_value_dp": Decimal("0"),
                    "opening_stock_value_tp": Decimal("0"),
                },
            )
            b = buckets[barcode]
            d = detail_buckets[barcode]
            primary = b["primary"]["qty"]
            secondary = b["secondary"]["qty"]
            ret = b["return"]["qty"]
            market = b["marketreturn"]["qty"]
            office = b["officereturn"]["qty"]
            opening_qty = _d(o["opening_stock"])
            closing = opening_qty + primary + ret + market - secondary - office
            rows.append(
                {
                    "barcode": barcode,
                    "productName": p.name if p else "",
                    "brand": p.brand.name if p and p.brand_id else "",
                    "category": p.category.name if p and p.category_id else "",
                    "openingStock": float(opening_qty),
                    "primary": float(primary),
                    "secondary": float(secondary),
                    "return": float(ret),
                    "marketReturn": float(market),
                    "officeReturn": float(office),
                    "closing": float(closing),
                    "primaryStocks": d.get("primary", []),
                    "secondarySales": d.get("secondary", []),
                    "returnReturns": d.get("return", []),
                    "marketReturnTransfers": d.get("marketreturn", []),
                    "officeReturnTransfers": d.get("officereturn", []),
                }
            )
        return rows

    @classmethod
    def area_stock_movement(
        cls, *, area_type: str, area_value: str, start_date, end_date, include_details: bool = False
    ) -> list[dict]:
        if not area_type or not start_date or not end_date:
            return []
        all_warehouses = (
            area_type.lower() == "warehouse" and str(area_value).upper() == "ALL"
        )
        if all_warehouses:
            names = get_canonical_warehouses()
        else:
            field_map = {"ASM": "asm", "RSM": "rsm", "Zone": "zone", "SOM": "som"}
            field = field_map.get(area_type)
            if not field:
                return []
            names = list(
                StockTransaction.objects.filter(**{field: area_value})
                .values_list("outlet__name", flat=True)
                .distinct()
            )

        combined = defaultdict(
            lambda: {
                "barcode": "",
                "productName": "",
                "brand": "",
                "category": "",
                "openingStock": Decimal("0"),
                "primary": Decimal("0"),
                "secondary": Decimal("0"),
                "return": Decimal("0"),
                "marketReturn": Decimal("0"),
                "officeReturn": Decimal("0"),
                "closing": Decimal("0"),
            }
        )
        for name in names:
            for row in cls.stock_movement(
                outlet_name=name, start_date=start_date, end_date=end_date
            ):
                c = combined[row["barcode"]]
                c["barcode"] = row["barcode"]
                c["productName"] = row["productName"]
                c["brand"] = row["brand"]
                c["category"] = row["category"]
                for k in (
                    "openingStock",
                    "primary",
                    "secondary",
                    "return",
                    "marketReturn",
                    "officeReturn",
                    "closing",
                ):
                    c[k] += _d(row[k])
                if include_details:
                    for field in MOVEMENT_DETAIL_FIELDS:
                        c.setdefault(field, []).extend(row[field])
        result = list(combined.values())
        for r in result:
            for k in ("openingStock", "primary", "secondary", "return", "marketReturn", "officeReturn", "closing"):
                r[k] = float(r[k])
        return result

    @staticmethod
    def area_options() -> dict:
        qs = StockTransaction.objects.all()
        return {
            "asm": sorted({v for v in qs.values_list("asm", flat=True).distinct() if v}),
            "rsm": sorted({v for v in qs.values_list("rsm", flat=True).distinct() if v}),
            "zone": sorted({v for v in qs.values_list("zone", flat=True).distinct() if v}),
            "som": sorted({v for v in qs.values_list("som", flat=True).distinct() if v}),
            "warehouses": get_canonical_warehouses(),
        }
