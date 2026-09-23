from decimal import Decimal

from django.test import TestCase

from apps.catalog.models import Product
from apps.inventory.services.stock import StockService
from apps.outlets.models import Outlet


class StockServiceTests(TestCase):
    def test_adjust_increments_and_blocks_negative(self):
        product = Product.objects.create(barcode="T1", name="Test")
        outlet = Outlet.objects.create(name="Northstar Hub")
        StockService.adjust(
            product=product,
            outlet=outlet,
            qty_delta=Decimal("10"),
            value_dp_delta=Decimal("100"),
            value_tp_delta=Decimal("110"),
        )
        row = StockService.adjust(
            product=product,
            outlet=outlet,
            qty_delta=Decimal("-3"),
            value_dp_delta=Decimal("-30"),
            value_tp_delta=Decimal("-33"),
        )
        self.assertEqual(row.current_stock, Decimal("7"))
        with self.assertRaises(Exception):
            StockService.adjust(
                product=product,
                outlet=outlet,
                qty_delta=Decimal("-100"),
            )
