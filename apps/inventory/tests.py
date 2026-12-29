from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import PermissionDenied

from apps.catalog.models import Product
from apps.inventory.models import OrderRequest, OrderRequestItem, OutletStock, StockTransaction
from apps.inventory.services.assistant import (
    Clarify,
    describe_inventory,
    ledger_answer,
    local_inventory_date,
    request_answer,
    resolve_question,
    stock_answer,
)
from apps.inventory.services.conversation import checked_lookup, preserve_lookup_scope
from apps.inventory.services.stock import StockService
from apps.outlets.models import Outlet


class AssistantLanguageTests(SimpleTestCase):
    products = [(1, "Product A", "PROD-A"), (2, "Product B", "PROD-B")]
    warehouses = {1: "Warehouse A", 2: "Warehouse B"}
    today = date(2026, 11, 30)

    def test_scope_from_previous_lookup_is_preserved_on_date_correction(self):
        lookup = preserve_lookup_scope(
            "Show closing stock for Product A as of 2026-12-01",
            "and what was it on 2026-12-01?",
            "Show current stock for Product A in Warehouse B",
            self.products, self.warehouses, self.today,
        )
        self.assertIn("Warehouse B", lookup)
        self.assertIn("2026-12-01", lookup)

    def test_explicit_warehouse_in_correction_is_not_overridden(self):
        lookup = preserve_lookup_scope(
            "Show current stock for Product A in Warehouse A",
            "no, just Warehouse A",
            "Show current stock for Product A in Warehouse B",
            self.products, self.warehouses, self.today,
        )
        self.assertIn("Warehouse A", lookup)
        self.assertNotIn("in Warehouse B", lookup)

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

    def test_stock_with_a_past_date_returns_an_as_of_balance(self):
        question, _ = resolve_question(
            "what was the stock of Product A on 2026-01-15", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual((question.start, question.end), (date(2026, 1, 15), date(2026, 1, 15)))

    def test_stock_for_a_period_is_kept_as_an_as_of_lookup(self):
        question, _ = resolve_question(
            "show stock last month", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertIsNotNone(question.end)

    def test_stock_today_still_returns_the_current_balance(self):
        question, _ = resolve_question(
            "show stock today", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (None, None))

    def test_posted_status_on_movements_is_accepted(self):
        question, _ = resolve_question(
            "posted movements for Product A last week", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertEqual(question.transfer_status, "posted")

    def test_who_question_shows_the_user_column(self):
        question, _ = resolve_question(
            "who moved Product A today", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.show_user)
        self.assertEqual(question.product_ids, {1})

    def test_person_after_by_is_captured_as_a_filter(self):
        question, _ = resolve_question(
            "movements by Karim last week", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertEqual(question.by_user, "karim")
        self.assertTrue(question.show_user)

    def test_party_name_is_captured_as_a_filter(self):
        question, _ = resolve_question(
            "show movements for party Chawkbazar Traders this month",
            self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertEqual(question.by_party, "chawkbazar traders")
        self.assertTrue(question.show_party)

    def test_person_filter_on_closing_balances_is_refused(self):
        with self.assertRaises(Clarify):
            resolve_question("show stock by Karim", self.products, self.warehouses, self.today)

    def test_value_question_selects_value_columns(self):
        question, _ = resolve_question(
            "show the value of stock out this week", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.show_value)
        self.assertIsNotNone(question.movement_types)
        self.assertNotIn("opening", question.movement_types)

    def test_pending_stock_entries_are_accepted_for_stock_intent(self):
        question, _ = resolve_question(
            "pending stock entries in Warehouse A", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual(question.transfer_status, "pending")
        self.assertEqual(question.warehouse_ids, {1})

    def test_adjustments_map_to_a_fuzzy_movement_type(self):
        question, _ = resolve_question(
            "show adjustments for Product A this month", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertEqual(question.type_like, "adjust")

    def test_transfer_totals_are_allowed(self):
        question, _ = resolve_question(
            "total transfers last month", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "transfer")
        self.assertTrue(question.summary)

    def test_average_movement_is_summarised(self):
        question, _ = resolve_question(
            "average stock out for Product A last week", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.averaging)
        self.assertTrue(question.summary)

    def test_movement_ranking_compares_warehouses(self):
        question, _ = resolve_question(
            "which warehouse moved the most Product A last month",
            self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertEqual(question.ranking, "highest")
        self.assertTrue(question.by_warehouse)
        self.assertTrue(question.summary)

    def test_most_recent_does_not_trigger_a_ranking(self):
        question, _ = resolve_question(
            "show the most recent movements", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertIsNone(question.ranking)

    def test_as_of_follow_up_re_dates_the_previous_stock_question(self):
        question, follow_up = resolve_question(
            "what about 2026-01-15", self.products, self.warehouses, self.today,
            previous_question="show stock for Product A",
        )
        self.assertTrue(follow_up)
        self.assertEqual(question.intent, "stock")
        self.assertEqual((question.start, question.end), (date(2026, 1, 15), date(2026, 1, 15)))

    def test_last_movement_means_the_most_recent_record(self):
        question, _ = resolve_question(
            "last movement?", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.latest)
        self.assertFalse(question.summary)
        self.assertIsNone(question.start)

    def test_when_the_last_movement_happened_is_understood(self):
        question, _ = resolve_question(
            "when did the last movement happen", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.latest)

    def test_last_week_is_still_a_date_range_not_a_newest_record(self):
        question, _ = resolve_question(
            "show movements last week", self.products, self.warehouses, self.today,
        )
        self.assertFalse(question.latest)
        self.assertIsNotNone(question.end)

    def test_corrections_are_interpreted_by_the_model_with_context(self):
        from apps.inventory.services.conversation import needs_conversation_context

        correction = "Not todays movement, I need to know when the last movement happened"
        self.assertTrue(needs_conversation_context(correction, "show stock for Product A"))
        self.assertFalse(needs_conversation_context("show stock for Product A", "whatever"))
        # Without earlier context there is nothing to inherit, so the rules answer first.
        self.assertFalse(needs_conversation_context(correction, ""))

    def test_prompt_instructs_the_model_to_keep_comparisons(self):
        # Regression: "no, least stock instead" must not degrade to a plain
        # listing because the model dropped the ranking word while rephrasing.
        from apps.inventory.services.conversation import SYSTEM_PROMPT

        self.assertIn("never drop the comparison", SYSTEM_PROMPT)
        self.assertIn("no, least stock instead", SYSTEM_PROMPT)

    def test_model_may_drop_a_date_hint_for_a_last_movement_lookup(self):
        question = checked_lookup(
            "Show the most recent movement",
            "Not todays movement, I need to know when the last movement happened",
            "show stock for Product A",
            self.products, self.warehouses, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.latest)

    def test_explicit_dates_win_over_a_redundant_period_word(self):
        question, _ = resolve_question(
            "show movements for Product A from 2026-11-01 to 2026-11-30 last month",
            self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2026, 11, 1), date(2026, 11, 30)))

    def test_a_today_gloss_does_not_override_the_requested_period(self):
        # Fixture "today" is 2026-11-30, so "last month" is October.
        question, _ = resolve_question(
            f"show movements for Product A last month on {self.today}",
            self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2026, 10, 1), date(2026, 10, 31)))

    def test_model_rephrase_cannot_swap_the_person(self):
        with self.assertRaises(Clarify):
            checked_lookup(
                "Show movement for Product A",
                "movements by Karim for Product A",
                "", self.products, self.warehouses, self.warehouses, self.today,
            )

    def test_month_names_resolve_to_a_full_month_range(self):
        question, _ = resolve_question(
            "value of movements in September", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "movement")
        self.assertTrue(question.show_value)
        self.assertTrue(question.summary)
        self.assertEqual((question.start, question.end), (date(2026, 9, 1), date(2026, 9, 30)))

    def test_month_name_with_an_explicit_year_uses_that_year(self):
        question, _ = resolve_question(
            "show movements in September 2025", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2025, 9, 1), date(2025, 9, 30)))

    def test_month_follow_up_re_dates_the_previous_question(self):
        question, follow_up = resolve_question(
            "what about September", self.products, self.warehouses, self.today,
            previous_question="show stock for Product A",
        )
        self.assertTrue(follow_up)
        self.assertEqual(question.intent, "stock")
        self.assertEqual((question.start, question.end), (date(2026, 9, 1), date(2026, 9, 30)))

    def test_may_as_a_modal_verb_is_not_a_date(self):
        question, _ = resolve_question(
            "may we check stock", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertIsNone(question.start)
        self.assertIsNone(question.end)

    def test_in_may_resolves_to_the_month(self):
        question, _ = resolve_question(
            "show movements in May", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2026, 5, 1), date(2026, 5, 31)))

    def test_reversed_month_order_answers_the_span_they_name(self):
        question, _ = resolve_question(
            "show movements in February and January", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2026, 1, 1), date(2026, 2, 28)))

    def test_december_and_january_rolls_into_the_new_year(self):
        # Said while December is the current month, the pair rolls forward.
        question, _ = resolve_question(
            "show movements in December and January", self.products, self.warehouses, date(2026, 12, 19),
        )
        self.assertEqual((question.start, question.end), (date(2026, 12, 1), date(2027, 1, 31)))
        # Said earlier in the year it is an ordinary ascending pair.
        question, _ = resolve_question(
            "show movements in December and January", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2025, 12, 1), date(2026, 1, 31)))

    def test_three_month_span_is_answered(self):
        question, _ = resolve_question(
            "show movements in January and February and March", self.products, self.warehouses, self.today,
        )
        self.assertEqual((question.start, question.end), (date(2026, 1, 1), date(2026, 3, 31)))

    def test_four_months_asks_for_one_range(self):
        with self.assertRaises(Clarify):
            resolve_question(
                "show movements in January and February and March and April",
                self.products, self.warehouses, self.today,
            )

    def test_running_out_ranks_the_lowest_balances(self):
        question, _ = resolve_question(
            "do we have any products running out", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertTrue(question.low_stock)
        self.assertTrue(question.summary)

    def test_which_warehouse_has_the_most_compares_warehouses(self):
        question, _ = resolve_question(
            "which warehouse has the most Product B", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual(question.ranking, "highest")
        self.assertTrue(question.by_warehouse)
        self.assertEqual(question.product_ids, {2})
        # Without a named product the answer still ranks the warehouses.
        question, _ = resolve_question(
            "which warehouse has the most stock", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.ranking, "highest")
        self.assertTrue(question.by_warehouse)
        self.assertEqual(question.product_ids, set())

    def test_waiting_for_approval_is_the_pending_queue(self):
        question, _ = resolve_question(
            "anything waiting for approval", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual(question.transfer_status, "pending")

    def test_transfer_question_without_a_date_lists_all_transfers(self):
        question, _ = resolve_question(
            "did we transfer any stock between warehouses", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "transfer")
        self.assertIsNone(question.start)
        self.assertIsNone(question.end)

    def test_everything_means_the_full_stock_listing(self):
        question, _ = resolve_question(
            "show me everything you have", self.products, self.warehouses, self.today,
        )
        self.assertEqual(question.intent, "stock")
        self.assertEqual(question.product_ids, set())
        self.assertEqual(question.warehouse_ids, set())
        self.assertFalse(question.summary)

    def test_tied_ranking_names_every_warehouse(self):
        question, _ = resolve_question(
            "which warehouse has the least stock", self.products, self.warehouses, self.today,
        )
        table = {
            "title": "Lowest stock by warehouse",
            "columns": ["Warehouse", "Quantity"],
            "rows": [["Warehouse B", "300"], ["Warehouse C", "300"]],
            "has_more": False,
        }
        message, _ = describe_inventory(question, [table], "All warehouses", None, self.products, 0)
        self.assertIn(
            "Warehouse B and Warehouse C are tied for the lowest recorded stock at 300 pcs", message,
        )
        # Positions of one product that tie across warehouses name the warehouses too.
        question, _ = resolve_question(
            "which warehouse has the least stock for Product B", self.products, self.warehouses, self.today,
        )
        table = {
            "title": "Current stock",
            "columns": ["Product", "Barcode", "Warehouse", "Quantity"],
            "rows": [
                ["Product B", "PROD-B", "Warehouse B", "100"],
                ["Product B", "PROD-B", "Warehouse C", "100"],
            ],
            "has_more": False,
        }
        message, _ = describe_inventory(question, [table], "All warehouses", None, self.products, 0)
        self.assertIn(
            "Warehouse B and Warehouse C are tied for the lowest recorded stock for Product B at 100 pcs",
            message,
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


class AssistantQueryTests(TestCase):
    """End-to-end query behaviour for the new assistant capabilities."""

    def setUp(self):
        self.product = Product.objects.create(barcode="T-ASOF", name="Asof Product")
        self.other = Product.objects.create(barcode="T-OTHER", name="Other Product")
        self.warehouse_a = Outlet.objects.create(name="Alpha Warehouse")
        self.warehouse_b = Outlet.objects.create(name="Beta Warehouse")
        self.products = [
            (self.product.pk, self.product.name, self.product.barcode),
            (self.other.pk, self.other.name, self.other.barcode),
        ]
        self.warehouses = {
            self.warehouse_a.pk: self.warehouse_a.name,
            self.warehouse_b.pk: self.warehouse_b.name,
        }
        self.today = local_inventory_date()

    def stock_row(self, question, outlet):
        tables = stock_answer(question, {outlet.pk}, 0)
        return tables[-1]

    def test_as_of_balance_subtracts_movements_after_the_date(self):
        # Current balance is 10: +20 on 5 Jan, -10 on 5 Feb.
        OutletStock.objects.create(
            product=self.product, outlet=self.warehouse_a,
            current_stock=Decimal("10"), opening_stock=Decimal("20"),
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("20"), date=date(2026, 1, 5),
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="secondary", quantity=Decimal("10"), date=date(2026, 2, 5),
        )
        question, _ = resolve_question(
            "show stock for Asof Product on 2026-01-31", self.products, self.warehouses, self.today,
        )
        table = self.stock_row(question, self.warehouse_a)
        self.assertEqual(table["title"], "Closing stock as of 2026-01-31")
        self.assertEqual(Decimal(table["rows"][0][3]), Decimal("20"))
        # After both movements the as-of balance equals the live balance.
        question, _ = resolve_question(
            "show stock for Asof Product on 2026-03-01", self.products, self.warehouses, self.today,
        )
        table = self.stock_row(question, self.warehouse_a)
        self.assertEqual(Decimal(table["rows"][0][3]), Decimal("10"))

    def test_value_and_user_columns_on_movements(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="secondary", quantity=Decimal("3"), date=self.today,
            dp=Decimal("5"), tp=Decimal("6"),
            user_name="Karim", party_name="Chawkbazar Traders",
            invoice_no="SO-1",
        )
        question, _ = resolve_question(
            "show the value and user of stock out for Asof Product today",
            self.products, self.warehouses, self.today,
        )
        self.assertTrue(question.show_value)
        self.assertTrue(question.show_user)
        table = ledger_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)[0]
        self.assertIn("Value (DP)", table["columns"])
        self.assertIn("User", table["columns"])
        row = table["rows"][0]
        self.assertEqual(row[table["columns"].index("Value (DP)")], "15")
        self.assertEqual(row[table["columns"].index("Value (TP)")], "18")
        self.assertEqual(row[table["columns"].index("User")], "Karim")

    def test_person_filter_limits_movements(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("5"), date=self.today, user_name="Karim",
        )
        StockTransaction.objects.create(
            product=self.other, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("7"), date=self.today, user_name="Nila",
        )
        question, _ = resolve_question(
            "movements by Karim today", self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk}, 0)[0]
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(table["rows"][0][1], "Asof Product")

    def test_pending_stock_entries_are_listed_with_their_type(self):
        order = OrderRequest.objects.create(
            invoice_no="PR-1", type="primary", outlet=self.warehouse_a,
            date=self.today, status=OrderRequest.Status.PENDING,
        )
        OrderRequestItem.objects.create(
            order_request=order, product=self.product, quantity=Decimal("50"),
        )
        question, _ = resolve_question(
            "pending stock entries for Asof Product", self.products, self.warehouses, self.today,
        )
        table = request_answer(question, {self.warehouse_a.pk}, 0)
        self.assertEqual(table["title"], "Pending stock entries")
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(table["rows"][0][table["columns"].index("Type")], "Stock in")
        self.assertEqual(Decimal(table["rows"][0][table["columns"].index("Quantity")]), Decimal("50"))

    def test_transfer_totals_count_the_sending_side_once(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="office return", quantity=Decimal("10"), date=self.today,
            transferred_to=self.warehouse_b.name,
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_b,
            type="market return", quantity=Decimal("10"), date=self.today,
            transferred_from=self.warehouse_a.name,
        )
        question, _ = resolve_question(
            "total transfers for Asof Product today", self.products, self.warehouses, self.today,
        )
        self.assertTrue(question.summary)
        table = ledger_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)[0]
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(Decimal(table["rows"][0][-1]), Decimal("10"))

    def test_adjustment_type_like_filters_free_form_types(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="stock adjustment", quantity=Decimal("4"), date=self.today,
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("9"), date=self.today,
        )
        question, _ = resolve_question(
            "show adjustments for Asof Product today", self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk}, 0)[0]
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(table["rows"][0][4], "stock adjustment")

    def test_movement_ranking_returns_the_top_warehouse(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("30"), date=self.today,
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_b,
            type="primary", quantity=Decimal("50"), date=self.today,
        )
        question, _ = resolve_question(
            "which warehouse moved the most Asof Product today",
            self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)[0]
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(table["rows"][0][0], "Beta Warehouse")
        self.assertEqual(Decimal(table["rows"][0][-1]), Decimal("50"))

    def test_average_movement_per_active_day(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="secondary", quantity=Decimal("6"), date=date(2026, 12, 1),
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="secondary", quantity=Decimal("4"), date=date(2026, 12, 2),
        )
        question, _ = resolve_question(
            "average stock out for Asof Product in 2026-12-01 to 2026-12-31",
            self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk}, 0)[0]
        self.assertIn("Average per day", table["columns"])
        row = table["rows"][0]
        self.assertEqual(row[table["columns"].index("Active days")], 2)
        self.assertEqual(Decimal(row[table["columns"].index("Average per day")]), Decimal("5.00"))

    def test_last_movement_returns_only_the_newest_record(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("5"), date=date(2026, 9, 21),
        )
        StockTransaction.objects.create(
            product=self.other, outlet=self.warehouse_b,
            type="secondary", quantity=Decimal("7"), date=date(2026, 11, 30),
        )
        question, _ = resolve_question(
            "last movement", self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)[0]
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(table["rows"][0][0], date(2026, 11, 30))
        self.assertEqual(table["rows"][0][1], "Other Product")
        message, _ = describe_inventory(
            question, [table], "All warehouses", "All recorded dates", self.products, 0,
        )
        self.assertIn("The last movement was 7 pcs of Other Product", message)
        self.assertIn("2026-11-30", message)

    def test_as_of_availability_filter_and_totals(self):
        # 5 received on 10 Jan, sold out on 1 Feb: current balance is 0.
        OutletStock.objects.create(
            product=self.product, outlet=self.warehouse_a, current_stock=Decimal("0"),
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("5"), date=date(2026, 1, 10),
        )
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="secondary", quantity=Decimal("5"), date=date(2026, 2, 1),
        )
        # As of 31 Jan the product still had 5 in stock, so it is not listed.
        question, _ = resolve_question(
            "out of stock for Asof Product on 2026-01-31", self.products, self.warehouses, self.today,
        )
        table = self.stock_row(question, self.warehouse_a)
        self.assertEqual(table["rows"], [])
        # As of 1 March it is gone, so the filter matches the reconstructed balance.
        question, _ = resolve_question(
            "out of stock for Asof Product on 2026-03-01", self.products, self.warehouses, self.today,
        )
        table = self.stock_row(question, self.warehouse_a)
        self.assertEqual(len(table["rows"]), 1)
        self.assertEqual(Decimal(table["rows"][0][3]), Decimal("0"))
        # Totals sum the reconstructed balances, not the live column.
        question, _ = resolve_question(
            "total stock on 2026-01-31", self.products, self.warehouses, self.today,
        )
        table = stock_answer(question, {self.warehouse_a.pk}, 0)[0]
        self.assertEqual(table["title"], "Total by product")
        self.assertEqual(Decimal(table["rows"][0][2]), Decimal("5"))

    def test_running_out_lists_products_from_lowest_to_highest(self):
        OutletStock.objects.create(
            product=self.product, outlet=self.warehouse_a,
            current_stock=Decimal("10"), opening_stock=Decimal("10"),
        )
        OutletStock.objects.create(
            product=self.other, outlet=self.warehouse_a,
            current_stock=Decimal("50"), opening_stock=Decimal("50"),
        )
        question, _ = resolve_question(
            "do we have any products running out", self.products, self.warehouses, self.today,
        )
        tables = stock_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)
        table = tables[-1]
        self.assertEqual(table["title"], "Total by product")
        self.assertEqual([row[0] for row in table["rows"]], ["Asof Product", "Other Product"])
        self.assertEqual([row[2] for row in table["rows"]], ["10", "50"])
        message, sections = describe_inventory(
            question, tables, "All warehouses", None, self.products, 0,
        )
        self.assertIn("Asof Product is the lowest on hand at 10 pcs", message)
        self.assertEqual(sections[0]["heading"], "Lowest to highest")

    def test_warehouse_ranking_totals_each_warehouse(self):
        OutletStock.objects.create(
            product=self.product, outlet=self.warehouse_a,
            current_stock=Decimal("30"), opening_stock=Decimal("30"),
        )
        OutletStock.objects.create(
            product=self.other, outlet=self.warehouse_a,
            current_stock=Decimal("5"), opening_stock=Decimal("5"),
        )
        OutletStock.objects.create(
            product=self.product, outlet=self.warehouse_b,
            current_stock=Decimal("10"), opening_stock=Decimal("10"),
        )
        question, _ = resolve_question(
            "which warehouse has the most stock", self.products, self.warehouses, self.today,
        )
        tables = stock_answer(question, {self.warehouse_a.pk, self.warehouse_b.pk}, 0)
        table = tables[0]
        self.assertEqual(table["columns"], ["Warehouse", "Quantity"])
        self.assertEqual(table["rows"][0][0], "Alpha Warehouse")
        self.assertEqual(table["rows"][0][1], "35")
        message, _ = describe_inventory(question, tables, "All warehouses", None, self.products, 0)
        self.assertIn("Alpha Warehouse has the highest recorded stock at 35 pcs", message)

    def test_value_of_movements_in_a_month_totals_the_values(self):
        StockTransaction.objects.create(
            product=self.product, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("4"), date=date(2026, 9, 15),
            dp=Decimal("5"), tp=Decimal("6"),
        )
        StockTransaction.objects.create(
            product=self.other, outlet=self.warehouse_a,
            type="primary", quantity=Decimal("3"), date=date(2026, 10, 5),
            dp=Decimal("5"), tp=Decimal("6"),
        )
        question, _ = resolve_question(
            "value of movements in September", self.products, self.warehouses, self.today,
        )
        table = ledger_answer(question, {self.warehouse_a.pk}, 0)[0]
        self.assertEqual(table["title"], "Movement totals by product and type")
        self.assertEqual(len(table["rows"]), 1)
        row = table["rows"][0]
        self.assertEqual(row[table["columns"].index("Quantity")], "4")
        self.assertEqual(row[table["columns"].index("Value (DP)")], "20")
        self.assertEqual(row[table["columns"].index("Value (TP)")], "24")
