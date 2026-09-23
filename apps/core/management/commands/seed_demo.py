"""Seed WMS with realistic FMCG distributor demo data and a full sales hierarchy."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice
from apps.finance.models import MoneyTransaction
from apps.inventory.models import OrderRequest, OrderRequestItem, OutletStock, StockTransaction
from apps.outlets.models import Outlet, get_canonical_warehouses
from apps.sales.models import Sale, SaleLine
from apps.targets.models import BrandTarget, CategoryTarget, UserTarget
from apps.tdda.models import TddaExpenseItem, TddaRecord
from apps.users.models import User

# --- Demo credentials ---
ADMIN_LOGIN = "admin@gmail.com"
ADMIN_PASSWORD = "admin"
STAFF_PASSWORD = "demo123"

# Sales hierarchy (used on transactions and subordinate users)
SOM_NAME = "Faisal Rahman"
RSM_NORTH = "Kabir Hossain"
RSM_SOUTH = "Nasreen Akter"
ASM_NORTH = "Rahman Uddin"
ASM_SOUTH = "Salma Begum"
ASM_WEST = "Anwar Haque"

# email, username, display name, role, outlet, zone, group, asm, rsm, som
USERS = [
    {
        "email": ADMIN_LOGIN,
        "username": "admin",
        "name": "System Administrator",
        "role": User.Role.ADMIN,
        "outlet": "",
        "zone": "Dhaka",
        "group": "HQ",
        "asm": "",
        "rsm": "",
        "som": "",
    },
    {
        "email": "faisal.rahman@wms-demo.local",
        "username": "faisal",
        "name": "Faisal Rahman",
        "role": User.Role.SOM,
        "outlet": "",
        "zone": "Dhaka",
        "group": "HQ",
        "asm": "",
        "rsm": "",
        "som": "",
    },
    {
        "email": "kabir.hossain@wms-demo.local",
        "username": "kabir",
        "name": "Kabir Hossain",
        "role": User.Role.RSM,
        "outlet": "",
        "zone": "North",
        "group": "A",
        "asm": "",
        "rsm": "",
        "som": SOM_NAME,
    },
    {
        "email": "nasreen.akter@wms-demo.local",
        "username": "nasreen",
        "name": "Nasreen Akter",
        "role": User.Role.RSM,
        "outlet": "",
        "zone": "South",
        "group": "B",
        "asm": "",
        "rsm": "",
        "som": SOM_NAME,
    },
    {
        "email": "rahman.uddin@wms-demo.local",
        "username": "rahman",
        "name": "Rahman Uddin",
        "role": User.Role.ASM,
        "outlet": "",
        "zone": "North",
        "group": "A",
        "asm": "",
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "salma.begum@wms-demo.local",
        "username": "salma",
        "name": "Salma Begum",
        "role": User.Role.ASM,
        "outlet": "",
        "zone": "South",
        "group": "B",
        "asm": "",
        "rsm": RSM_SOUTH,
        "som": SOM_NAME,
    },
    {
        "email": "anwar.haque@wms-demo.local",
        "username": "anwar",
        "name": "Anwar Haque",
        "role": User.Role.ASM,
        "outlet": "",
        "zone": "West",
        "group": "RL",
        "asm": "",
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "karim@wms-demo.local",
        "username": "karim",
        "name": "Karim Ahmed",
        "role": User.Role.WH,
        "outlet": "Northstar Hub",
        "zone": "North",
        "group": "A",
        "asm": ASM_NORTH,
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "nila@wms-demo.local",
        "username": "nila",
        "name": "Nila Rahman",
        "role": User.Role.WH,
        "outlet": "Green Valley Hub",
        "zone": "South",
        "group": "B",
        "asm": ASM_SOUTH,
        "rsm": RSM_SOUTH,
        "som": SOM_NAME,
    },
    {
        "email": "jamal@wms-demo.local",
        "username": "jamal",
        "name": "Jamal Uddin",
        "role": User.Role.WH,
        "outlet": "Redline Depot",
        "zone": "West",
        "group": "RL",
        "asm": ASM_WEST,
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "rafi@wms-demo.local",
        "username": "rafi",
        "name": "Rafi Chowdhury",
        "role": User.Role.SO,
        "outlet": "Northstar Hub",
        "zone": "North",
        "group": "A",
        "asm": ASM_NORTH,
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "imran@wms-demo.local",
        "username": "imran",
        "name": "Imran Khan",
        "role": User.Role.SO,
        "outlet": "Northstar Hub",
        "zone": "North",
        "group": "A",
        "asm": ASM_NORTH,
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
    {
        "email": "sadiya@wms-demo.local",
        "username": "sadiya",
        "name": "Sadiya Begum",
        "role": User.Role.SO,
        "outlet": "Green Valley Hub",
        "zone": "South",
        "group": "B",
        "asm": ASM_SOUTH,
        "rsm": RSM_SOUTH,
        "som": SOM_NAME,
    },
    {
        "email": "farhana@wms-demo.local",
        "username": "farhana",
        "name": "Farhana Islam",
        "role": User.Role.SO,
        "outlet": "Redline Depot",
        "zone": "West",
        "group": "RL",
        "asm": ASM_WEST,
        "rsm": RSM_NORTH,
        "som": SOM_NAME,
    },
]

SEED_LOGINS = [row["email"] for row in USERS]

CATEGORIES = [
    "Air Freshener 300ML: Lattafa",
    "Almond Oil: RS",
    "Armaf",
    "Baby Range: Clariss",
    "Body Spray 150ML: Assorted",
    "Deodrants: Clariss",
    "Face Wash: Clariss",
    "Face Wash: Earth Beauty & You",
    "Layer'r Shot Deodorant",
    "Layer'r Shot Perfume",
    "Oils: Clariss",
    "Perfume 50ML: Assorted",
    "Perfumes: Armaf",
    "Shampoo: Clariss",
    "Shower Gel 380ML: Earth Beauty & You",
    "Sunflower Oil: RS",
]

BRANDS = [
    "Lattafa",
    "Clariss",
    "Layer'r",
    "RS",
    "Armaf",
    "Earth Beauty & You",
    "Assorted",
    "Colour Me",
]

# barcode, name, category, brand, dp, tp, mrp
PRODUCTS = [
    ("8901034567001", "Lattafa Air Freshener 300ML — Oud", "Air Freshener 300ML: Lattafa", "Lattafa", "85", "105", "130"),
    ("8901034567002", "Lattafa Air Freshener 300ML — Musk", "Air Freshener 300ML: Lattafa", "Lattafa", "85", "105", "130"),
    ("8901034567003", "Lattafa Air Freshener 300ML — Rose", "Air Freshener 300ML: Lattafa", "Lattafa", "85", "105", "130"),
    ("8901034567004", "Clariss Face Wash 100ML — Aloe", "Face Wash: Clariss", "Clariss", "45", "58", "75"),
    ("8901034567005", "Clariss Face Wash 100ML — Neem", "Face Wash: Clariss", "Clariss", "45", "58", "75"),
    ("8901034567006", "Clariss Baby Lotion 200ML", "Baby Range: Clariss", "Clariss", "62", "78", "95"),
    ("8901034567007", "Clariss Baby Shampoo 200ML", "Baby Range: Clariss", "Clariss", "58", "72", "90"),
    ("8901034567008", "Clariss Deodorant Roll-On 50ML", "Deodrants: Clariss", "Clariss", "38", "48", "60"),
    ("8901034567009", "Clariss Shampoo 400ML — Keratin", "Shampoo: Clariss", "Clariss", "72", "88", "110"),
    ("8901034567010", "Clariss Coconut Oil 200ML", "Oils: Clariss", "Clariss", "95", "115", "145"),
    ("8901034567011", "Layer'r Shot Deodorant 150ML — Ice", "Layer'r Shot Deodorant", "Layer'r", "92", "112", "140"),
    ("8901034567012", "Layer'r Shot Deodorant 150ML — Wild", "Layer'r Shot Deodorant", "Layer'r", "92", "112", "140"),
    ("8901034567013", "Layer'r Shot Perfume 100ML — Noir", "Layer'r Shot Perfume", "Layer'r", "145", "175", "220"),
    ("8901034567014", "Layer'r Shot Perfume 100ML — Azure", "Layer'r Shot Perfume", "Layer'r", "145", "175", "220"),
    ("8901034567015", "RS Almond Oil 100ML", "Almond Oil: RS", "RS", "118", "142", "175"),
    ("8901034567016", "RS Almond Oil 200ML", "Almond Oil: RS", "RS", "198", "235", "290"),
    ("8901034567017", "RS Sunflower Oil 1L", "Sunflower Oil: RS", "RS", "165", "195", "240"),
    ("8901034567018", "RS Sunflower Oil 2L", "Sunflower Oil: RS", "RS", "310", "365", "450"),
    ("8901034567019", "Armaf Club De Nuit 105ML", "Armaf", "Armaf", "285", "340", "420"),
    ("8901034567020", "Armaf Ventana 100ML", "Perfumes: Armaf", "Armaf", "320", "385", "480"),
    ("8901034567021", "Armaf Odyssey 100ML", "Perfumes: Armaf", "Armaf", "295", "355", "440"),
    ("8901034567022", "Assorted Body Spray 150ML — Sport", "Body Spray 150ML: Assorted", "Assorted", "72", "88", "110"),
    ("8901034567023", "Assorted Body Spray 150ML — Fresh", "Body Spray 150ML: Assorted", "Assorted", "72", "88", "110"),
    ("8901034567024", "Earth Beauty Face Wash 120ML", "Face Wash: Earth Beauty & You", "Earth Beauty & You", "52", "65", "82"),
    ("8901034567025", "Earth Beauty Shower Gel 380ML — Lavender", "Shower Gel 380ML: Earth Beauty & You", "Earth Beauty & You", "78", "95", "118"),
    ("8901034567026", "Earth Beauty Shower Gel 380ML — Citrus", "Shower Gel 380ML: Earth Beauty & You", "Earth Beauty & You", "78", "95", "118"),
]

OUTLETS = [
    {
        "name": "Northstar Hub",
        "proprietor_name": "Monir Hossain",
        "address": "Plot 12–14, Tongi Industrial Area, Gazipur 1710",
        "contact_number": "01711112222",
        "nid_number": "1985123456789",
        "bin_number": "000123456-0101",
        "tin_number": "123456789",
        "current_due": "84250",
        "opening_due": "65000",
    },
    {
        "name": "Green Valley Hub",
        "proprietor_name": "Sharmin Akter",
        "address": "Road 4, Lake City, Uttara Sector 7, Dhaka 1230",
        "contact_number": "01822334455",
        "nid_number": "1990234567890",
        "bin_number": "000234567-0202",
        "tin_number": "234567890",
        "current_due": "52800",
        "opening_due": "48000",
    },
    {
        "name": "Redline Depot",
        "proprietor_name": "Jamal Uddin",
        "address": "House 18, Road 5, Mirpur DOHS, Dhaka 1216",
        "contact_number": "01933445566",
        "nid_number": "1988345678901",
        "bin_number": "000345678-0303",
        "tin_number": "345678901",
        "current_due": "21500",
        "opening_due": "18000",
    },
]

PRICE_LEVELS = [
    ("Retail", "Retail price"),
    ("Trade", "Trade / dealer price"),
    ("MT", "Modern trade"),
]

# Per-outlet base stock multiplier (fast movers get higher qty in _seed_stock)
STOCK_BASE = {
    "Northstar Hub": Decimal("120"),
    "Green Valley Hub": Decimal("145"),
    "Redline Depot": Decimal("95"),
}

# barcode suffix -> qty factor (1.0 = base)
STOCK_FACTORS = {
    "017": "1.4",   # 1L oil — high volume
    "018": "0.8",   # 2L oil
    "019": "0.35",  # premium perfume
    "020": "0.35",
    "021": "0.35",
    "013": "0.5",   # Layer'r perfume
    "014": "0.5",
}

SEED_BARCODES = [p[0] for p in PRODUCTS]


class Command(BaseCommand):
    help = "Seed realistic WMS demo data (FMCG catalog, hierarchy, stock, sales, targets)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Remove previous seed data then re-insert.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["force"]:
            self._clear_seed()
            self.stdout.write("Cleared previous seed rows.")

        if User.objects.filter(phone_number=ADMIN_LOGIN).exists() and not options["force"]:
            self.stdout.write("Seed already present. Use --force to replace.")
            return

        users = self._seed_users()
        categories = self._seed_categories()
        brands = self._seed_brands()
        price_levels = self._seed_price_levels()
        products = self._seed_products(categories, brands, price_levels)
        outlets = self._seed_outlets()
        self._seed_stock(products, outlets)
        self._seed_targets(users, categories, brands)
        self._seed_sales(users, products, outlets)
        self._seed_stock_transactions(users, products, outlets)
        self._seed_money_transactions(users, outlets)
        self._seed_order_requests(users, products, outlets)
        self._seed_tdda(users)

        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self._print_credentials()

    def _print_credentials(self) -> None:
        self.stdout.write("")
        self.stdout.write("  Logins (email + password):")
        self.stdout.write(f"    ADMIN  {ADMIN_LOGIN:<35} {ADMIN_PASSWORD}")
        for row in USERS:
            if row["role"] == User.Role.ADMIN:
                continue
            self.stdout.write(
                f"    {row['role']:<5}  {row['email']:<35} {STAFF_PASSWORD}  "
                f"({row['name']}, {row['zone'] or 'HQ'})"
            )

    def _clear_seed(self):
        all_logins = SEED_LOGINS
        outlet_names = list(get_canonical_warehouses())
        OrderRequestItem.all_objects.filter(order_request__outlet__name__in=outlet_names).delete()
        OrderRequest.all_objects.filter(outlet__name__in=outlet_names).delete()
        SaleLine.all_objects.filter(sale__outlet__name__in=outlet_names).delete()
        Sale.all_objects.filter(outlet__name__in=outlet_names).delete()
        StockTransaction.all_objects.filter(outlet__name__in=outlet_names).delete()
        MoneyTransaction.all_objects.filter(outlet__name__in=outlet_names).delete()
        TddaExpenseItem.all_objects.filter(record__user__phone_number__in=all_logins).delete()
        TddaRecord.all_objects.filter(user__phone_number__in=all_logins).delete()
        UserTarget.all_objects.filter(user__phone_number__in=all_logins).delete()
        CategoryTarget.all_objects.filter(user__phone_number__in=all_logins).delete()
        BrandTarget.all_objects.filter(user__phone_number__in=all_logins).delete()
        OutletStock.all_objects.filter(product__barcode__in=SEED_BARCODES).delete()
        ProductPrice.all_objects.filter(product__barcode__in=SEED_BARCODES).delete()
        Product.all_objects.filter(barcode__in=SEED_BARCODES).delete()
        for user in User.all_objects.filter(phone_number__in=all_logins):
            user.hard_delete()

    def _seed_users(self) -> dict[str, User]:
        users: dict[str, User] = {}
        for row in USERS:
            is_admin = row["role"] == User.Role.ADMIN
            user, _ = User.all_objects.update_or_create(
                phone_number=row["email"],
                defaults={
                    "username": row["username"],
                    "first_name": row["name"],
                    "email": row["email"],
                    "role": row["role"],
                    "outlet": row["outlet"],
                    "zone": row["zone"],
                    "group": row["group"],
                    "asm": row["asm"],
                    "rsm": row["rsm"],
                    "som": row["som"],
                    "is_staff": is_admin,
                    "is_superuser": is_admin,
                    "deleted_at": None,
                },
            )
            user.set_password(ADMIN_PASSWORD if is_admin else STAFF_PASSWORD)
            user.save()
            users[row["email"]] = user
            users[f"{row['role']}:{row['email']}"] = user
            self.stdout.write(f"  user {row['email']} ({row['role']})")
        return users

    def _seed_categories(self) -> dict[str, Category]:
        out = {}
        for name in CATEGORIES:
            cat, _ = Category.objects.get_or_create(name=name)
            out[name] = cat
        return out

    def _seed_brands(self) -> dict[str, Brand]:
        out = {}
        for name in BRANDS:
            brand, _ = Brand.objects.get_or_create(name=name)
            out[name] = brand
        return out

    def _seed_price_levels(self) -> dict[str, PriceLevel]:
        out = {}
        for name, display in PRICE_LEVELS:
            pl, _ = PriceLevel.objects.get_or_create(name=name, defaults={"display_name": display})
            out[name] = pl
        return out

    def _seed_products(
        self,
        categories: dict[str, Category],
        brands: dict[str, Brand],
        price_levels: dict[str, PriceLevel],
    ) -> list[Product]:
        products = []
        retail = price_levels["Retail"]
        trade = price_levels["Trade"]
        for barcode, name, cat_name, brand_name, dp, tp, mrp in PRODUCTS:
            product, _ = Product.objects.update_or_create(
                barcode=barcode,
                defaults={
                    "name": name,
                    "category": categories[cat_name],
                    "brand": brands[brand_name],
                    "dp": Decimal(dp),
                    "tp": Decimal(tp),
                    "mrp": Decimal(mrp),
                },
            )
            ProductPrice.objects.update_or_create(
                product=product,
                price_level=retail,
                outlet_name="",
                defaults={"dp": Decimal(dp), "tp": Decimal(tp), "mrp": Decimal(mrp)},
            )
            ProductPrice.objects.update_or_create(
                product=product,
                price_level=trade,
                outlet_name="",
                defaults={
                    "dp": Decimal(dp) * Decimal("0.95"),
                    "tp": Decimal(tp) * Decimal("0.95"),
                    "mrp": Decimal(mrp),
                },
            )
            products.append(product)
            self.stdout.write(f"  product {barcode}")
        return products

    def _seed_outlets(self) -> dict[str, Outlet]:
        out = {}
        for row in OUTLETS:
            outlet, _ = Outlet.objects.update_or_create(
                name=row["name"],
                defaults={
                    "proprietor_name": row["proprietor_name"],
                    "address": row["address"],
                    "contact_number": row["contact_number"],
                    "nid_number": row["nid_number"],
                    "bin_number": row["bin_number"],
                    "tin_number": row["tin_number"],
                    "current_due": Decimal(row["current_due"]),
                    "opening_due": Decimal(row["opening_due"]),
                },
            )
            out[row["name"]] = outlet
            self.stdout.write(f"  outlet {row['name']}")
        return out

    def _stock_qty(self, barcode: str, outlet_name: str) -> Decimal:
        base = STOCK_BASE[outlet_name]
        suffix = barcode[-3:]
        factor = Decimal(STOCK_FACTORS.get(suffix, "1.0"))
        return (base * factor).quantize(Decimal("1"))

    def _seed_stock(self, products: list[Product], outlets: dict[str, Outlet]) -> None:
        for product in products:
            for outlet_name, outlet in outlets.items():
                qty = self._stock_qty(product.barcode, outlet_name)
                OutletStock.objects.update_or_create(
                    product=product,
                    outlet=outlet,
                    defaults={
                        "opening_stock": qty,
                        "current_stock": qty,
                        "opening_stock_value_dp": qty * product.dp,
                        "opening_stock_value_tp": qty * product.tp,
                        "current_stock_value_dp": qty * product.dp,
                        "current_stock_value_tp": qty * product.tp,
                    },
                )

    def _seed_targets(
        self,
        users: dict[str, User],
        categories: dict[str, Category],
        brands: dict[str, Brand],
    ) -> None:
        y = timezone.localdate().year
        m = timezone.localdate().month
        karim = users["karim@wms-demo.local"]
        nila = users["nila@wms-demo.local"]
        jamal = users["jamal@wms-demo.local"]
        rafi = users["rafi@wms-demo.local"]
        imran = users["imran@wms-demo.local"]
        sadiya = users["sadiya@wms-demo.local"]
        farhana = users["farhana@wms-demo.local"]

        user_targets = [
            (karim, "385000", "325000"),
            (nila, "420000", "355000"),
            (jamal, "310000", "265000"),
            (rafi, "520000", "445000"),
            (imran, "480000", "410000"),
            (sadiya, "495000", "425000"),
            (farhana, "365000", "312000"),
        ]
        for user, tp, dp in user_targets:
            UserTarget.objects.update_or_create(
                user=user, year=y, month=m,
                defaults={"tp": Decimal(tp), "dp": Decimal(dp)},
            )

        cat_targets = [
            (karim, "Sunflower Oil: RS", "95000"),
            (karim, "Face Wash: Clariss", "42000"),
            (nila, "Layer'r Shot Deodorant", "88000"),
            (nila, "Shampoo: Clariss", "52000"),
            (rafi, "Perfumes: Armaf", "125000"),
            (imran, "Air Freshener 300ML: Lattafa", "68000"),
            (sadiya, "Body Spray 150ML: Assorted", "72000"),
            (farhana, "Shower Gel 380ML: Earth Beauty & You", "54000"),
        ]
        for user, cat_name, target in cat_targets:
            CategoryTarget.objects.update_or_create(
                user=user, year=y, month=m, category=categories[cat_name],
                defaults={"target": Decimal(target)},
            )

        brand_targets = [
            (nila, "Layer'r", "115000"),
            (nila, "Clariss", "82000"),
            (jamal, "RS", "98000"),
            (jamal, "Armaf", "76000"),
            (sadiya, "Lattafa", "65000"),
            (rafi, "Armaf", "142000"),
            (farhana, "Earth Beauty & You", "58000"),
        ]
        for user, brand_name, target in brand_targets:
            BrandTarget.objects.update_or_create(
                user=user, year=y, month=m, brand=brands[brand_name],
                defaults={"target": Decimal(target)},
            )

    def _create_sale(
        self,
        user: User,
        outlet: Outlet,
        sale_date,
        customer: str,
        route: str,
        lines: list[tuple[Product, int]],
        memo: str = "",
    ) -> None:
        total_tp = total_dp = total_mrp = Decimal("0")
        sale = Sale.objects.create(
            user=user,
            outlet=outlet,
            so=user.first_name,
            asm=user.asm,
            rsm=user.rsm,
            som=user.som,
            zone=user.zone,
            route=route,
            memo=memo,
            sale_date=sale_date,
            customer=customer,
        )
        for product, qty in lines:
            qty = Decimal(qty)
            line_tp = product.tp * qty
            line_dp = product.dp * qty
            line_mrp = product.mrp * qty
            SaleLine.objects.create(
                sale=sale,
                product=product,
                quantity=qty,
                tp=line_tp,
                dp=line_dp,
                mrp=line_mrp,
                brand_name=product.brand.name if product.brand_id else "",
                category_name=product.category.name if product.category_id else "",
            )
            total_tp += line_tp
            total_dp += line_dp
            total_mrp += line_mrp
        sale.total_tp = total_tp
        sale.total_dp = total_dp
        sale.total_mrp = total_mrp
        sale.save(update_fields=["total_tp", "total_dp", "total_mrp", "updated_at"])

    def _seed_sales(
        self,
        users: dict[str, User],
        products: list[Product],
        outlets: dict[str, Outlet],
    ) -> None:
        p = {prod.barcode: prod for prod in products}
        start = timezone.localdate().replace(day=1)
        month_tag = start.strftime("%Y%m")

        rows = [
            (
                users["karim@wms-demo.local"],
                outlets["Northstar Hub"],
                start + timedelta(days=1),
                "Agargaon General Store",
                "Route N-01 Tongi",
                [(p["8901034567017"], 48), (p["8901034567008"], 36), (p["8901034567004"], 24)],
                f"Primary dispatch {month_tag}",
            ),
            (
                users["rafi@wms-demo.local"],
                outlets["Northstar Hub"],
                start + timedelta(days=3),
                "Shwapno Uttara Sector 3",
                "Route N-02 Uttara",
                [(p["8901034567019"], 12), (p["8901034567011"], 8), (p["8901034567001"], 20)],
                "Modern trade replenishment",
            ),
            (
                users["imran@wms-demo.local"],
                outlets["Northstar Hub"],
                start + timedelta(days=5),
                "Karwan Bazar Traders",
                "Route N-03 Farmgate",
                [(p["8901034567011"], 24), (p["8901034567012"], 30), (p["8901034567022"], 18)],
                "",
            ),
            (
                users["sadiya@wms-demo.local"],
                outlets["Green Valley Hub"],
                start + timedelta(days=2),
                "Meena Bazar Bashundhara",
                "Route S-01 Bashundhara",
                [(p["8901034567011"], 36), (p["8901034567013"], 15), (p["8901034567009"], 40)],
                "",
            ),
            (
                users["sadiya@wms-demo.local"],
                outlets["Green Valley Hub"],
                start + timedelta(days=6),
                "Daily Shopping Malibagh",
                "Route S-02 Malibagh",
                [(p["8901034567025"], 28), (p["8901034567024"], 22), (p["8901034567015"], 35)],
                "",
            ),
            (
                users["farhana@wms-demo.local"],
                outlets["Redline Depot"],
                start + timedelta(days=4),
                "Mirpur Kitchen Market",
                "Route W-01 Mirpur",
                [(p["8901034567016"], 20), (p["8901034567018"], 15), (p["8901034567010"], 18)],
                "",
            ),
            (
                users["jamal@wms-demo.local"],
                outlets["Redline Depot"],
                start + timedelta(days=7),
                "Mohammadpur Dept. Store",
                "Route W-02 Mohammadpur",
                [(p["8901034567020"], 10), (p["8901034567021"], 8), (p["8901034567023"], 25)],
                "End-of-week push",
            ),
        ]
        for user, outlet, sale_date, customer, route, lines, memo in rows:
            self._create_sale(user, outlet, sale_date, customer, route, lines, memo)

    def _seed_stock_transactions(
        self,
        users: dict[str, User],
        products: list[Product],
        outlets: dict[str, Outlet],
    ) -> None:
        p = {prod.barcode: prod for prod in products}
        today = timezone.localdate()
        month_tag = today.strftime("%Y%m")

        wh_rows = [
            (users["karim@wms-demo.local"], "Northstar Hub", "primary", p["8901034567017"], 240, 2, f"PR-{month_tag}-NST-001", ""),
            (users["karim@wms-demo.local"], "Northstar Hub", "secondary", p["8901034567001"], 18, 4, f"SO-{month_tag}-NST-014", "Agargaon General Store"),
            (users["nila@wms-demo.local"], "Green Valley Hub", "primary", p["8901034567011"], 180, 1, f"PR-{month_tag}-GVH-001", ""),
            (users["nila@wms-demo.local"], "Green Valley Hub", "secondary", p["8901034567013"], 22, 5, f"SO-{month_tag}-GVH-021", "Meena Bazar Bashundhara"),
            (users["jamal@wms-demo.local"], "Redline Depot", "primary", p["8901034567015"], 150, 3, f"PR-{month_tag}-RDL-001", ""),
            (users["jamal@wms-demo.local"], "Redline Depot", "secondary", p["8901034567020"], 6, 6, f"SO-{month_tag}-RDL-008", "Mirpur Kitchen Market"),
        ]
        for user, outlet_name, txn_type, product, qty, days_ago, invoice_no, party in wh_rows:
            outlet = outlets[outlet_name]
            StockTransaction.objects.create(
                product=product,
                outlet=outlet,
                type=txn_type,
                quantity=Decimal(qty),
                date=today - timedelta(days=days_ago),
                user=user,
                user_name=user.first_name,
                asm=user.asm,
                rsm=user.rsm,
                som=user.som,
                zone=user.zone,
                dp=product.dp,
                tp=product.tp,
                party_name=party,
                invoice_no=invoice_no,
            )

    def _seed_money_transactions(self, users: dict[str, User], outlets: dict[str, Outlet]) -> None:
        today = timezone.localdate()
        admin = users[ADMIN_LOGIN]
        rows = [
            (outlets["Northstar Hub"], users["rafi@wms-demo.local"], "18500", "cash", "North"),
            (outlets["Northstar Hub"], users["imran@wms-demo.local"], "12200", "bkash", "North"),
            (outlets["Green Valley Hub"], users["sadiya@wms-demo.local"], "24800", "bank", "South"),
            (outlets["Green Valley Hub"], users["nila@wms-demo.local"], "9600", "cash", "South"),
            (outlets["Redline Depot"], users["farhana@wms-demo.local"], "14300", "cash", "West"),
            (outlets["Redline Depot"], users["jamal@wms-demo.local"], "8750", "bkash", "West"),
        ]
        for outlet, user, amount, mode, zone in rows:
            MoneyTransaction.objects.create(
                outlet=outlet,
                user=user,
                so=user.first_name,
                amount=Decimal(amount),
                type="payment",
                payment_mode=mode,
                date=today - timedelta(days=1),
                created_by=admin.first_name,
                asm=user.asm,
                rsm=user.rsm,
                zone=zone,
            )

    def _seed_order_requests(
        self,
        users: dict[str, User],
        products: list[Product],
        outlets: dict[str, Outlet],
    ) -> None:
        p = {prod.barcode: prod for prod in products}
        today = timezone.localdate()
        month_tag = today.strftime("%Y%m")
        rows = [
            (
                f"PR-{month_tag}-GVH-002",
                outlets["Green Valley Hub"],
                users["nila@wms-demo.local"],
                "South",
                "Unilever Bangladesh Ltd.",
                [(p["8901034567011"], 120), (p["8901034567012"], 96)],
            ),
            (
                f"PR-{month_tag}-RDL-002",
                outlets["Redline Depot"],
                users["jamal@wms-demo.local"],
                "West",
                "RS Consumer Products",
                [(p["8901034567015"], 80), (p["8901034567017"], 200)],
            ),
            (
                f"PR-{month_tag}-NST-002",
                outlets["Northstar Hub"],
                users["karim@wms-demo.local"],
                "North",
                "Lattafa BD Distribution",
                [(p["8901034567001"], 60), (p["8901034567002"], 60), (p["8901034567003"], 45)],
            ),
        ]
        for invoice_no, outlet, user, zone, party, items in rows:
            order = OrderRequest.objects.create(
                invoice_no=invoice_no,
                type="primary",
                outlet=outlet,
                date=today,
                status=OrderRequest.Status.PENDING,
                asm=user.asm,
                rsm=user.rsm,
                zone=zone,
                user=user,
                user_name=user.first_name,
                party_name=party,
            )
            for product, qty in items:
                OrderRequestItem.objects.create(
                    order_request=order,
                    product=product,
                    quantity=Decimal(qty),
                    dp=product.dp,
                    tp=product.tp,
                )

    def _seed_tdda(self, users: dict[str, User]) -> None:
        month = timezone.localdate().strftime("%Y-%m")
        today = timezone.localdate()
        rows = [
            (
                users["karim@wms-demo.local"],
                "2340",
                [
                    ("Tongi depot to Uttara delivery", "1200"),
                    ("Loading labour — Northstar", "450"),
                    ("Parking & gate pass", "120"),
                    ("Fuel — pickup van", "570"),
                ],
                "August field support — Northstar Hub",
            ),
            (
                users["nila@wms-demo.local"],
                "1875",
                [
                    ("Dhaka–Gazipur expressway toll", "350"),
                    ("Outlet audit travel — Bashundhara", "680"),
                    ("Client meeting refreshment", "420"),
                    ("Courier — price revision forms", "425"),
                ],
                "Green Valley Hub — August TDDA",
            ),
            (
                users["rafi@wms-demo.local"],
                "1620",
                [
                    ("Route N-02 outlet visits (4 days)", "1100"),
                    ("Mobile data — field app", "320"),
                    ("Uttara–Farmgate transport", "200"),
                ],
                "SO North — week 1 market coverage",
            ),
            (
                users["sadiya@wms-demo.local"],
                "980",
                [
                    ("Malibagh route travel", "480"),
                    ("Sample display materials", "500"),
                ],
                "South zone activation spend",
            ),
        ]
        for user, total, items, notes in rows:
            record, _ = TddaRecord.objects.update_or_create(
                user=user,
                month=month,
                defaults={"total_expense": Decimal(total), "notes": notes},
            )
            TddaExpenseItem.all_objects.filter(record=record).delete()
            for i, (title, amount) in enumerate(items):
                TddaExpenseItem.objects.create(
                    record=record,
                    title=title,
                    amount=Decimal(amount),
                    date=today - timedelta(days=i + 1),
                )
