from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import PermissionDenied

from apps.catalog.models import Product
from apps.inventory.services.assistant import Clarify, describe_inventory, resolve_question
from apps.inventory.services.conversation import checked_lookup
from apps.inventory.services.stock import StockService
from apps.outlets.models import Outlet


class AssistantLanguageTests(SimpleTestCase):
    products = [(1, "Product A", "PROD-A"), (2, "Product B", "PROD-B")]
    warehouses = {1: "Warehouse A", 2: "Warehouse B"}
    today = date(2026, 11, 30)

    def test_warehouse_product_question_lists_recorded_closing_quantities(self):
        question, _ = resolve_question(
            "how many products are in warehouse A", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual(question.warehouse_ids, {1})
        self.assertFalse(question.summary)
        table = {
            "title": "Current stock",
            "rows": [
                ["Product A", "PROD-A", "Warehouse A", "100.0000"],
                ["Product B", "PROD-B", "Warehouse A", "120.2500"],
            ],
            "has_more": False,
        }
        _, sections = describe_inventory(question, [table], "Warehouse A", None, self.products, 0)
        self.assertEqual(sections, [{
            "heading": "Warehouse A",
            "items": ["Product A — 100 pcs", "Product B — 120.25 pcs"],
        }])

    def test_today_movement_accepts_both_chat_spellings(self):
        for word in ("todays", "today’s"):
            with self.subTest(word=word):
                question, _ = resolve_question(
                    f"Product A {word} movement", self.products, self.warehouses, self.today,
                )
                self.assertEqual(question.intent, "movement")
                self.assertEqual(question.product_ids, {1})
                self.assertEqual((question.start, question.end), (self.today, self.today))

    def test_model_rephrase_cannot_swap_product_or_drop_date(self):
        original = "Tell me about Product A’s activity yesterday"
        for lookup in ("Show movement for Product B yesterday", "Show movement for Product A"):
            with self.subTest(lookup=lookup), self.assertRaises(Clarify):
                checked_lookup(lookup, original, "", self.products, self.warehouses, self.warehouses, self.today)

    def test_model_rephrase_cannot_hide_an_out_of_scope_warehouse(self):
        with self.assertRaises(PermissionDenied):
            checked_lookup(
                "Show stock in Warehouse A", "Could you give me the figures for Warehouse B?",
                "Show stock in Warehouse A", self.products, self.warehouses, {1: "Warehouse A"}, self.today,
            )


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
