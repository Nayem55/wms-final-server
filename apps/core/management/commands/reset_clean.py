"""Wipe ALL data and leave a clean minimal dataset.

Keeps only the admin user, then creates:
  * 3 products:   Product A, Product B, Product C
  * 3 warehouses: Warehouse A, Warehouse B, Warehouse C
  * 10 pcs stock of every product in every warehouse

Usage:
    python manage.py reset_clean
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.admin.models import LogEntry
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.db import transaction
from rest_framework.authtoken.models import Token

from apps.catalog.models import Brand, Category, PriceLevel, Product, ProductPrice
from apps.finance.models import MoneyTransaction
from apps.inventory.models import (
    OrderRequest,
    OrderRequestItem,
    OutletStock,
    StockTransaction,
)
from apps.outlets.models import Outlet
from apps.sales.models import Sale, SaleLine
from apps.targets.models import BrandTarget, CategoryTarget, UserTarget
from apps.tdda.models import TddaExpenseItem, TddaRecord
from apps.users.models import User

ADMIN_LOGIN = "admin@gmail.com"
ADMIN_PASSWORD = "admin"

STOCK_QTY = Decimal("10")

# barcode, name, dp, tp, mrp
PRODUCTS = [
    ("1000000000001", "Product A", Decimal("100"), Decimal("120"), Decimal("150")),
    ("1000000000002", "Product B", Decimal("100"), Decimal("120"), Decimal("150")),
    ("1000000000003", "Product C", Decimal("100"), Decimal("120"), Decimal("150")),
]

WAREHOUSES = ["Warehouse A", "Warehouse B", "Warehouse C"]


class Command(BaseCommand):
    help = (
        "Delete ALL data, keep only admin, then seed 3 products, "
        "3 warehouses and 10 pcs stock each."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write("Wiping all data ...")
        self._wipe()

        self.stdout.write("Creating admin user ...")
        self._seed_admin()

        self.stdout.write("Creating products / warehouses / stock ...")
        products = self._seed_products()
        outlets = self._seed_outlets()
        self._seed_stock(products, outlets)

        self.stdout.write(self.style.SUCCESS("Done. Clean dataset ready."))
        self.stdout.write("")
        self.stdout.write("  Products:   " + ", ".join(p.name for p in products))
        self.stdout.write("  Warehouses: " + ", ".join(o.name for o in outlets))
        self.stdout.write("  Stock:      %s pcs per product per warehouse" % STOCK_QTY)
        self.stdout.write("")
        self.stdout.write("  Login: %s / %s" % (ADMIN_LOGIN, ADMIN_PASSWORD))

    # ------------------------------------------------------------------ wipe
    def _wipe(self) -> None:
        # Children first so PROTECT foreign keys never block the delete.
        TddaExpenseItem.all_objects.all().delete()
        TddaRecord.all_objects.all().delete()

        BrandTarget.all_objects.all().delete()
        CategoryTarget.all_objects.all().delete()
        UserTarget.all_objects.all().delete()

        OrderRequestItem.all_objects.all().delete()
        OrderRequest.all_objects.all().delete()

        SaleLine.all_objects.all().delete()
        Sale.all_objects.all().delete()

        StockTransaction.all_objects.all().delete()
        OutletStock.all_objects.all().delete()
        MoneyTransaction.all_objects.all().delete()

        ProductPrice.all_objects.all().delete()
        Product.all_objects.all().delete()
        Brand.all_objects.all().delete()
        Category.all_objects.all().delete()
        PriceLevel.all_objects.all().delete()

        Outlet.all_objects.all().delete()

        Token.objects.all().delete()
        LogEntry.objects.all().delete()
        Session.objects.all().delete()

        # Remove every user (admin is re-created below).
        User.all_objects.all().delete()

    # ------------------------------------------------------------------ seed
    def _seed_admin(self) -> User:
        user, _ = User.all_objects.update_or_create(
            phone_number=ADMIN_LOGIN,
            defaults={
                "username": "admin",
                "first_name": "System Administrator",
                "last_name": "",
                "email": ADMIN_LOGIN,
                "role": User.Role.ADMIN,
                "outlet": "",
                "zone": "",
                "group": "",
                "asm": "",
                "rsm": "",
                "som": "",
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
                "deleted_at": None,
            },
        )
        user.set_password(ADMIN_PASSWORD)
        user.save()
        return user

    def _seed_products(self) -> list[Product]:
        products = []
        for barcode, name, dp, tp, mrp in PRODUCTS:
            product, _ = Product.all_objects.update_or_create(
                barcode=barcode,
                defaults={
                    "name": name,
                    "category": None,
                    "brand": None,
                    "dp": dp,
                    "tp": tp,
                    "mrp": mrp,
                },
            )
            products.append(product)
        return products

    def _seed_outlets(self) -> list[Outlet]:
        outlets = []
        for name in WAREHOUSES:
            outlet, _ = Outlet.all_objects.update_or_create(name=name, defaults={})
            outlets.append(outlet)
        return outlets

    def _seed_stock(self, products: list[Product], outlets: list[Outlet]) -> None:
        for product in products:
            for outlet in outlets:
                OutletStock.all_objects.update_or_create(
                    product=product,
                    outlet=outlet,
                    defaults={
                        "opening_stock": STOCK_QTY,
                        "current_stock": STOCK_QTY,
                        "opening_stock_value_dp": STOCK_QTY * product.dp,
                        "opening_stock_value_tp": STOCK_QTY * product.tp,
                        "current_stock_value_dp": STOCK_QTY * product.dp,
                        "current_stock_value_tp": STOCK_QTY * product.tp,
                    },
                )
