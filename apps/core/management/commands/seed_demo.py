"""Seed WMS with a clean, professional Bangladesh warehouse demo dataset.

Roles: only ``ADMIN`` and ``WH`` (warehouse in-charge).  Admin enters stock
(primary / order requests); the warehouse user of that warehouse checks and
confirms.  Product names are generic FMCG goods — no company or brand names.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Category, PriceLevel, Product, ProductPrice
from apps.finance.models import MoneyTransaction
from apps.inventory.models import OrderRequest, OrderRequestItem, OutletStock, StockTransaction
from apps.outlets.models import Outlet, get_canonical_warehouses
from apps.sales.models import Sale, SaleLine
from apps.targets.models import CategoryTarget, UserTarget
from apps.tdda.models import TddaExpenseItem, TddaRecord
from apps.users.models import User

# --- Demo credentials ---
ADMIN_LOGIN = "admin@gmail.com"
ADMIN_PASSWORD = "admin"
STAFF_PASSWORD = "demo123"

# login (phone number), username, display name, role, warehouse, zone, group, email
USERS = [
    {
        "login": ADMIN_LOGIN,
        "username": "admin",
        "name": "System Administrator",
        "role": User.Role.ADMIN,
        "outlet": "",
        "zone": "Dhaka",
        "group": "Head Office",
        "email": ADMIN_LOGIN,
    },
    {
        "login": "01711110001",
        "username": "karim",
        "name": "Karim Ahmed",
        "role": User.Role.WH,
        "outlet": "Dhaka Central Warehouse",
        "zone": "Dhaka",
        "group": "Central",
        "email": "karim@warehouse.local",
    },
    {
        "login": "01822220002",
        "username": "nila",
        "name": "Nila Rahman",
        "role": User.Role.WH,
        "outlet": "Chattogram Port Warehouse",
        "zone": "Chattogram",
        "group": "Port",
        "email": "nila@warehouse.local",
    },
    {
        "login": "01933330003",
        "username": "jamal",
        "name": "Jamal Uddin",
        "role": User.Role.WH,
        "outlet": "Sylhet Regional Warehouse",
        "zone": "Sylhet",
        "group": "North-East",
        "email": "jamal@warehouse.local",
    },
]

SEED_LOGINS = [row["login"] for row in USERS]

CATEGORIES = [
    "Air Freshener",
    "Almond Oil",
    "Baby Care",
    "Body Spray",
    "Cooking Oil",
    "Deodorant",
    "Detergent",
    "Face Wash",
    "Hair Oil",
    "Perfume",
    "Shampoo",
    "Shower Gel",
    "Skin Care",
    "Soap",
    "Toothpaste",
]

# barcode, name, category, dp, tp, mrp, stock factor
PRODUCTS = [
    ("8901000000001", "Air Freshener 300ML — Oud", "Air Freshener", "85", "105", "130", "1.0"),
    ("8901000000002", "Air Freshener 300ML — Musk", "Air Freshener", "85", "105", "130", "1.0"),
    ("8901000000003", "Air Freshener 300ML — Rose", "Air Freshener", "85", "105", "130", "1.0"),
    ("8901000000004", "Face Wash 100ML — Aloe", "Face Wash", "45", "58", "75", "1.1"),
    ("8901000000005", "Face Wash 100ML — Neem", "Face Wash", "45", "58", "75", "1.1"),
    ("8901000000006", "Baby Lotion 200ML", "Baby Care", "62", "78", "95", "0.8"),
    ("8901000000007", "Baby Shampoo 200ML", "Baby Care", "58", "72", "90", "0.8"),
    ("8901000000008", "Deodorant Roll-On 50ML", "Deodorant", "38", "48", "60", "1.2"),
    ("8901000000009", "Shampoo 400ML — Keratin", "Shampoo", "72", "88", "110", "1.0"),
    ("8901000000010", "Shampoo 400ML — Anti-Dandruff", "Shampoo", "72", "88", "110", "1.0"),
    ("8901000000011", "Hair Oil 200ML — Coconut", "Hair Oil", "95", "115", "145", "1.0"),
    ("8901000000012", "Body Spray 150ML — Sport", "Body Spray", "72", "88", "110", "1.1"),
    ("8901000000013", "Body Spray 150ML — Fresh", "Body Spray", "72", "88", "110", "1.1"),
    ("8901000000014", "Perfume 100ML — Noir", "Perfume", "145", "175", "220", "0.4"),
    ("8901000000015", "Perfume 100ML — Azure", "Perfume", "145", "175", "220", "0.4"),
    ("8901000000016", "Perfume 50ML — Classic", "Perfume", "95", "118", "150", "0.5"),
    ("8901000000017", "Cooking Oil 1L — Sunflower", "Cooking Oil", "165", "195", "240", "1.4"),
    ("8901000000018", "Cooking Oil 2L — Sunflower", "Cooking Oil", "310", "365", "450", "0.8"),
    ("8901000000019", "Almond Oil 100ML", "Almond Oil", "118", "142", "175", "0.9"),
    ("8901000000020", "Almond Oil 200ML", "Almond Oil", "198", "235", "290", "0.7"),
    ("8901000000021", "Shower Gel 380ML — Lavender", "Shower Gel", "78", "95", "118", "0.9"),
    ("8901000000022", "Shower Gel 380ML — Citrus", "Shower Gel", "78", "95", "118", "0.9"),
    ("8901000000023", "Body Lotion 250ML", "Skin Care", "110", "132", "165", "0.8"),
    ("8901000000024", "Beauty Soap 100G — Sandalwood", "Soap", "42", "52", "65", "1.3"),
    ("8901000000025", "Toothpaste 140G — Herbal", "Toothpaste", "68", "82", "100", "1.2"),
    ("8901000000026", "Detergent Powder 1KG", "Detergent", "135", "158", "190", "1.0"),
]

# Warehouses (the Outlet model stores the warehouses)
WAREHOUSES = [
    {
        "name": "Dhaka Central Warehouse",
        "proprietor_name": "Monir Hossain",
        "address": "Plot 12–14, Tongi Industrial Area, Gazipur, Dhaka 1710",
        "contact_number": "01711119999",
        "nid_number": "1985123456789",
        "bin_number": "000123456-0101",
        "tin_number": "123456789",
        "current_due": "84250",
        "opening_due": "65000",
    },
    {
        "name": "Chattogram Port Warehouse",
        "proprietor_name": "Sharmin Akter",
        "address": "Karnaphuli Export Processing Zone, Chattogram 4216",
        "contact_number": "01822228888",
        "nid_number": "1990234567890",
        "bin_number": "000234567-0202",
        "tin_number": "234567890",
        "current_due": "52800",
        "opening_due": "48000",
    },
    {
        "name": "Sylhet Regional Warehouse",
        "proprietor_name": "Jamal Uddin",
        "address": "Ambarkhana Point, Sylhet 3100",
        "contact_number": "01933337777",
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

# Per-warehouse base stock (fast movers get more via the product factor)
STOCK_BASE = {
    "Dhaka Central Warehouse": Decimal("120"),
    "Chattogram Port Warehouse": Decimal("145"),
    "Sylhet Regional Warehouse": Decimal("95"),
}

SEED_BARCODES = [p[0] for p in PRODUCTS]


class Command(BaseCommand):
    help = "Seed a clean Bangladesh warehouse demo (admin + WH roles, generic products)."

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
        price_levels = self._seed_price_levels()
        products = self._seed_products(categories, price_levels)
        warehouses = self._seed_warehouses()
        self._seed_stock(products, warehouses)
        self._seed_targets(users, categories)
        self._seed_sales(users, products, warehouses)
        self._seed_stock_transactions(users, products, warehouses)
        self._seed_money_transactions(users, warehouses)
        self._seed_order_requests(users, products, warehouses)
        self._seed_tdda(users)

        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self._print_credentials()

    def _print_credentials(self) -> None:
        self.stdout.write("")
        self.stdout.write("  Logins (phone number / email  +  password):")
        self.stdout.write(f"    ADMIN  {ADMIN_LOGIN:<22} {ADMIN_PASSWORD}")
        for row in USERS:
            if row["role"] == User.Role.ADMIN:
                continue
            self.stdout.write(
                f"    {row['role']:<5}  {row['login']:<22} {STAFF_PASSWORD}  "
                f"({row['name']}, {row['outlet']})"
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
                phone_number=row["login"],
                defaults={
                    "username": row["username"],
                    "first_name": row["name"],
                    "email": row["email"],
                    "role": row["role"],
                    "outlet": row["outlet"],
                    "zone": row["zone"],
                    "group": row["group"],
                    "asm": "",
                    "rsm": "",
                    "som": "",
                    "is_staff": is_admin,
                    "is_superuser": is_admin,
                    "is_active": True,
                    "deleted_at": None,
                },
            )
            user.set_password(ADMIN_PASSWORD if is_admin else STAFF_PASSWORD)
            user.save()
            users[row["login"]] = user
            users[row["username"]] = user
            self.stdout.write(f"  user {row['login']} ({row['role']}) — {row['name']}")
        return users

    def _seed_categories(self) -> dict[str, Category]:
        out = {}
        for name in CATEGORIES:
            cat, _ = Category.objects.get_or_create(name=name)
            out[name] = cat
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
        price_levels: dict[str, PriceLevel],
    ) -> list[Product]:
        products = []
        retail = price_levels["Retail"]
        trade = price_levels["Trade"]
        for barcode, name, cat_name, dp, tp, mrp, _factor in PRODUCTS:
            product, _ = Product.objects.update_or_create(
                barcode=barcode,
                defaults={
                    "name": name,
                    "category": categories[cat_name],
                    "brand": None,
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
            self.stdout.write(f"  product {barcode} — {name}")
        return products

    def _seed_warehouses(self) -> dict[str, Outlet]:
        out = {}
        for row in WAREHOUSES:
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
            self.stdout.write(f"  warehouse {row['name']}")
        return out

    def _stock_qty(self, factor: str, outlet_name: str) -> Decimal:
        base = STOCK_BASE[outlet_name]
        return (base * Decimal(factor)).quantize(Decimal("1"))

    def _seed_stock(self, products: list[Product], warehouses: dict[str, Outlet]) -> None:
        factors = {row[0]: row[6] for row in PRODUCTS}
        for product in products:
            factor = factors[product.barcode]
            for name, outlet in warehouses.items():
                qty = self._stock_qty(factor, name)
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

    def _seed_targets(self, users: dict[str, User], categories: dict[str, Category]) -> None:
        y = timezone.localdate().year
        m = timezone.localdate().month
        karim = users["karim"]
        nila = users["nila"]
        jamal = users["jamal"]

        user_targets = [
            (karim, "385000", "325000"),
            (nila, "420000", "355000"),
            (jamal, "310000", "265000"),
        ]
        for user, tp, dp in user_targets:
            UserTarget.objects.update_or_create(
                user=user, year=y, month=m,
                defaults={"tp": Decimal(tp), "dp": Decimal(dp)},
            )

        cat_targets = [
            (karim, "Cooking Oil", "95000"),
            (karim, "Face Wash", "42000"),
            (nila, "Body Spray", "88000"),
            (nila, "Shampoo", "52000"),
            (jamal, "Detergent", "68000"),
            (jamal, "Soap", "54000"),
        ]
        for user, cat_name, target in cat_targets:
            CategoryTarget.objects.update_or_create(
                user=user, year=y, month=m, category=categories[cat_name],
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
        warehouses: dict[str, Outlet],
    ) -> None:
        p = {prod.barcode: prod for prod in products}
        start = timezone.localdate().replace(day=1)
        month_tag = start.strftime("%Y%m")

        rows = [
            (
                users["karim"],
                warehouses["Dhaka Central Warehouse"],
                start + timedelta(days=1),
                "Karwan Bazar Wholesale Market",
                "Route-01 Dhaka",
                [(p["8901000000017"], 48), (p["8901000000008"], 36), (p["8901000000004"], 24)],
                f"Primary dispatch {month_tag}",
            ),
            (
                users["karim"],
                warehouses["Dhaka Central Warehouse"],
                start + timedelta(days=3),
                "New Market Retailers",
                "Route-02 Dhaka",
                [(p["8901000000014"], 12), (p["8901000000012"], 8), (p["8901000000001"], 20)],
                "Weekend replenishment",
            ),
            (
                users["nila"],
                warehouses["Chattogram Port Warehouse"],
                start + timedelta(days=2),
                "Chawkbazar Traders",
                "Route-01 Chattogram",
                [(p["8901000000012"], 36), (p["8901000000009"], 40), (p["8901000000015"], 15)],
                "",
            ),
            (
                users["nila"],
                warehouses["Chattogram Port Warehouse"],
                start + timedelta(days=6),
                "Agrabad Super Shop",
                "Route-02 Chattogram",
                [(p["8901000000021"], 28), (p["8901000000023"], 22), (p["8901000000019"], 35)],
                "",
            ),
            (
                users["jamal"],
                warehouses["Sylhet Regional Warehouse"],
                start + timedelta(days=4),
                "Zindabazar Retail Mart",
                "Route-01 Sylhet",
                [(p["8901000000020"], 20), (p["8901000000018"], 15), (p["8901000000011"], 18)],
                "",
            ),
            (
                users["jamal"],
                warehouses["Sylhet Regional Warehouse"],
                start + timedelta(days=7),
                "Ambarkhana General Store",
                "Route-02 Sylhet",
                [(p["8901000000025"], 30), (p["8901000000024"], 40), (p["8901000000026"], 25)],
                "End-of-week push",
            ),
        ]
        for user, outlet, sale_date, customer, route, lines, memo in rows:
            self._create_sale(user, outlet, sale_date, customer, route, lines, memo)

    def _seed_stock_transactions(
        self,
        users: dict[str, User],
        products: list[Product],
        warehouses: dict[str, Outlet],
    ) -> None:
        p = {prod.barcode: prod for prod in products}
        today = timezone.localdate()
        month_tag = today.strftime("%Y%m")

        wh_rows = [
            (users["karim"], "Dhaka Central Warehouse", "primary", p["8901000000017"], 240, 2, f"PR-{month_tag}-DHK-001", ""),
            (users["karim"], "Dhaka Central Warehouse", "secondary", p["8901000000001"], 18, 4, f"SO-{month_tag}-DHK-014", "Karwan Bazar Wholesale Market"),
            (users["nila"], "Chattogram Port Warehouse", "primary", p["8901000000012"], 180, 1, f"PR-{month_tag}-CTG-001", ""),
            (users["nila"], "Chattogram Port Warehouse", "secondary", p["8901000000009"], 22, 5, f"SO-{month_tag}-CTG-021", "Chawkbazar Traders"),
            (users["jamal"], "Sylhet Regional Warehouse", "primary", p["8901000000019"], 150, 3, f"PR-{month_tag}-SYL-001", ""),
            (users["jamal"], "Sylhet Regional Warehouse", "secondary", p["8901000000020"], 6, 6, f"SO-{month_tag}-SYL-008", "Zindabazar Retail Mart"),
        ]
        for user, warehouse_name, txn_type, product, qty, days_ago, invoice_no, party in wh_rows:
            outlet = warehouses[warehouse_name]
            StockTransaction.objects.create(
                product=product,
                outlet=outlet,
                type=txn_type,
                quantity=Decimal(qty),
                date=today - timedelta(days=days_ago),
                user=user,
                user_name=user.first_name,
                asm="",
                rsm="",
                som="",
                zone=user.zone,
                dp=product.dp,
                tp=product.tp,
                party_name=party,
                invoice_no=invoice_no,
            )

    def _seed_money_transactions(self, users: dict[str, User], warehouses: dict[str, Outlet]) -> None:
        today = timezone.localdate()
        admin = users[ADMIN_LOGIN]
        rows = [
            (warehouses["Dhaka Central Warehouse"], users["karim"], "18500", "cash", "Dhaka"),
            (warehouses["Chattogram Port Warehouse"], users["nila"], "24800", "bank", "Chattogram"),
            (warehouses["Sylhet Regional Warehouse"], users["jamal"], "14300", "bkash", "Sylhet"),
            (warehouses["Dhaka Central Warehouse"], users["karim"], "12200", "nagad", "Dhaka"),
            (warehouses["Chattogram Port Warehouse"], users["nila"], "9600", "cash", "Chattogram"),
            (warehouses["Sylhet Regional Warehouse"], users["jamal"], "8750", "cash", "Sylhet"),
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
                asm="",
                rsm="",
                zone=zone,
            )

    def _seed_order_requests(
        self,
        users: dict[str, User],
        products: list[Product],
        warehouses: dict[str, Outlet],
    ) -> None:
        """Stock entries made by admin, awaiting confirmation by the warehouse user."""
        p = {prod.barcode: prod for prod in products}
        today = timezone.localdate()
        month_tag = today.strftime("%Y%m")
        admin = users[ADMIN_LOGIN]
        rows = [
            (
                f"PR-{month_tag}-DHK-002",
                warehouses["Dhaka Central Warehouse"],
                "Dhaka",
                "Gazipur Supply House",
                [(p["8901000000001"], 60), (p["8901000000002"], 60), (p["8901000000003"], 45)],
            ),
            (
                f"PR-{month_tag}-CTG-002",
                warehouses["Chattogram Port Warehouse"],
                "Chattogram",
                "Chattogram Supply House",
                [(p["8901000000012"], 120), (p["8901000000013"], 96)],
            ),
            (
                f"PR-{month_tag}-SYL-002",
                warehouses["Sylhet Regional Warehouse"],
                "Sylhet",
                "Sylhet Supply House",
                [(p["8901000000019"], 80), (p["8901000000017"], 200)],
            ),
        ]
        for invoice_no, outlet, zone, party, items in rows:
            order = OrderRequest.objects.create(
                invoice_no=invoice_no,
                type="primary",
                outlet=outlet,
                date=today,
                status=OrderRequest.Status.PENDING,
                asm="",
                rsm="",
                zone=zone,
                user=admin,
                user_name=admin.first_name,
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
                users["karim"],
                "2340",
                [
                    ("Truck delivery — Gazipur to Dhaka", "1200"),
                    ("Loading & unloading labour", "450"),
                    ("Highway toll — Dhaka", "180"),
                    ("Depot fuel & maintenance", "510"),
                ],
                "Monthly delivery expenses — Dhaka Central Warehouse",
            ),
            (
                users["nila"],
                "1875",
                [
                    ("Delivery — Chattogram city routes", "980"),
                    ("Port handling charges", "420"),
                    ("Loading labour — Chattogram", "475"),
                ],
                "Monthly delivery expenses — Chattogram Port Warehouse",
            ),
            (
                users["jamal"],
                "1620",
                [
                    ("Delivery — Sylhet to Sunamganj", "1100"),
                    ("Highway toll — Sylhet", "220"),
                    ("Depot fuel & maintenance", "300"),
                ],
                "Monthly delivery expenses — Sylhet Regional Warehouse",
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
