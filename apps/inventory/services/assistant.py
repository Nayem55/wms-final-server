import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import F, Q, Sum, Window
from django.db.models.functions import Lower, Rank, Trim
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.catalog.models import Product
from apps.inventory.models import OrderRequest, OrderRequestItem, OutletStock, StockTransaction
from apps.inventory.services.stock import StockService
from apps.outlets.models import Outlet
from apps.users.models import User


PAGE_SIZE = 25
DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"
PERIOD_PATTERN = r"\b(?:todays?|yesterdays?|(?:this|last) (?:week|month|year)|last \d+ days?)\b"
HELP = (
    "Ask about current stock, posted movements, stock in, stock out, or transfers. "
    "Use the full product or warehouse name, or a product barcode. "
    "For dates, try today, last 7 days, or a range like 2026-01-01 to 2026-01-31."
)
FILLER = set(
    "a about across all an and any are as at available balance balances by can check closing current currently data "
    "details display do does each for from give had has have how i in info information inventory is last "
    "list many me month much my now of on our out per please product products quantity quantities records "
    "report remaining show stock summary tell the their there times to today total transaction transactions "
    "units was warehouse warehouses we what whats were which with wise you".split()
)


class Clarify(ValueError):
    pass


@dataclass
class Question:
    intent: str
    product_ids: set[int]
    warehouse_ids: set[int]
    start: date | None
    end: date | None
    movement_types: set[str] | None
    summary: bool
    source: str | None = None
    destination: str | None = None
    transfer_status: str | None = None
    between_warehouses: tuple[str, str] | None = None
    by_warehouse: bool = False
    ranking: str | None = None
    availability: str | None = None


def normalize(value):
    value = re.sub(r"(?<=\w)['’]s\b", "", value.casefold())
    return " ".join(re.findall(r"[^\W_]+", value))


def extract_dates(message, today):
    message = re.sub(r"\b(today|yesterday)['’]s\b", r"\1", message.casefold())
    ranges = re.findall(
        rf"\b({DATE_PATTERN})\s*(?:to|through|and|–|—|\.\.)\s*({DATE_PATTERN})\b", message
    )
    explicit = re.findall(rf"\b{DATE_PATTERN}\b", message)
    periods = re.findall(PERIOD_PATTERN, message)
    if len(explicit) > 2 or len(periods) > 1 or (explicit and periods):
        raise Clarify("Please give one date or one inclusive date range.")
    if explicit:
        try:
            dates = [date.fromisoformat(value) for value in explicit]
        except ValueError:
            raise Clarify("Please enter valid dates in YYYY-MM-DD format.") from None
        if len(dates) == 2:
            if not ranges or dates[0] > dates[1]:
                raise Clarify("Enter the earlier and later dates as YYYY-MM-DD to YYYY-MM-DD.")
            start, end = dates
        elif re.search(rf"\b(?:since|from|after)\s+{DATE_PATTERN}", message):
            start = dates[0] + timedelta(days=bool(re.search(r"\bafter\b", message)))
            end = None
        elif re.search(rf"\b(?:before|until|through|to)\s+{DATE_PATTERN}", message):
            start = None
            end = dates[0] - timedelta(days=bool(re.search(r"\bbefore\b", message)))
        else:
            start = end = dates[0]
        message = re.sub(
            rf"\b(?:(?:from|between|since|after|before|until|through|to|on)\s+)?"
            rf"{DATE_PATTERN}(?:\s*(?:to|through|and|–|—|\.\.)\s*{DATE_PATTERN})?\b",
            " period ", message,
        )
        return message, start, end
    if not periods:
        return message, None, None
    period = periods[0].rstrip("s") if periods[0] in {"todays", "yesterdays"} else periods[0]
    message = re.sub(PERIOD_PATTERN, " period ", message)
    if period == "today":
        return message, today, today
    if period == "yesterday":
        return message, today - timedelta(days=1), today - timedelta(days=1)
    if period.endswith(("day", "days")):
        days = int(period.split()[1])
        if not 1 <= days <= 3660:
            raise Clarify("Use a range of 1 to 3,660 days or enter specific dates.")
        return message, today - timedelta(days=days - 1), today
    if period.endswith("week"):
        start = today - timedelta(days=today.weekday())
    elif period.endswith("month"):
        start = today.replace(day=1)
    else:
        start = today.replace(month=1, day=1)
    if period.startswith("this"):
        return message, start, today
    end = start - timedelta(days=1)
    if period.endswith("week"):
        return message, end - timedelta(days=6), end
    return message, end.replace(day=1, month=end.month if period.endswith("month") else 1), end


def extract_entities(message, products, warehouses):
    matches = defaultdict(set)
    for pk, name, barcode in products:
        matches[normalize(name)].add(("product", pk))
        matches[normalize(barcode)].add(("product", pk))
    for pk, name in warehouses.items():
        matches[normalize(name)].add(("warehouse", pk))
    # Resolve longer names first so a short product name cannot consume part of another name.
    remaining = f" {normalize(message)} "
    found = {"product": set(), "warehouse": set()}
    positions = {}
    for label in sorted(matches, key=len, reverse=True):
        if not label or f" {label} " not in remaining:
            continue
        if len(matches[label]) != 1:
            raise Clarify(f'“{label}” matches multiple records. Use the product barcode or full warehouse name.')
        kind, pk = next(iter(matches[label]))
        marker = f"{kind}ref{len(positions)}"
        positions[marker] = pk
        remaining = re.sub(rf"(?<= ){re.escape(label)}(?= )", marker, remaining)
        found[kind].add(pk)
    route = {
        direction: [warehouses[positions[marker]] for marker in re.findall(
            rf"\b{direction} (?:warehouse )?(warehouseref\d+)\b", remaining
        )]
        for direction in ("from", "to")
    }
    if any(len(names) > 1 for names in route.values()):
        raise Clarify("Use one source and one destination warehouse per transfer question.")
    between = re.search(
        r"\bbetween (?:warehouse )?(warehouseref\d+) and (?:warehouse )?(warehouseref\d+)\b",
        remaining,
    )
    if between:
        names = tuple(warehouses[positions[marker]] for marker in between.groups())
        if len(set(names)) != 2 or any(route.values()) or len(found["warehouse"]) != 2:
            raise Clarify("Name exactly two different warehouses for transfers between warehouses.")
        route["between"] = names
        remaining = remaining[:between.start()] + remaining[between.start() + len("between "):]
    remaining = re.sub(r"\b(product|warehouse)ref\d+\b", r" \1entity ", remaining)
    return " ".join(remaining.split()), found, route


def parse_question(message, products, warehouses, today):
    message, start, end = extract_dates(message, today)
    words, entities, route = extract_entities(message, products, warehouses)
    transfers = re.search(r"\b(?:transfer(?:red|s)?|office return|market return)\b", words)
    inbound = re.search(r"\b(?:stock\s*in(?! (?:warehouse )?warehouseentity\b)|came in|received|receipts?|inbound|incoming|primary)\b", words)
    outbound = re.search(r"\b(?:stock\s*out|stock in (?:and )?out|went out|sent out|shipped|dispatch(?:es|ed)?|outbound|outgoing|secondary)\b", words)
    movement = re.search(r"\b(?:movements?|transactions?|history|opening|returns?)\b", words)
    warehouse_listing = re.search(
        r"\b(?:how many (?:different )?products|what (?:products|items)|which (?:products|items)|list (?:the )?(?:products|items))\b",
        words,
    )
    inventory = warehouse_listing or re.search(r"\b(?:stock|stocked|inventory|balance|on hand|available|left)\b", words) or (
        entities["product"] and re.search(r"\bhow (?:many|much)\b", words)
    )
    source = next(iter(route["from"]), None)
    destination = next(iter(route["to"]), None)
    between = route.get("between")
    status = re.search(r"\b(pending|confirmed|posted|completed)\b", words)
    if re.search(r"\bproduct a\b|\b(?:for|of) product\s*$", words):
        raise Clarify("Which product? Enter its full name or barcode.")
    if re.search(r"\b(?:in|at|from|to) warehouse\s*$", words):
        raise Clarify("Which warehouse? Enter its full name.")
    if transfers:
        intent = "transfer"
    elif warehouse_listing and re.search(r"\b(?:in stock|out of stock)\b", words):
        intent = "stock"
    elif inbound or outbound or movement:
        intent = "movement"
    elif inventory:
        intent = "stock"
    else:
        raise Clarify(HELP)

    if intent == "stock" and (start or end):
        if start == today == end and not re.search(r"\b(?:opening|historical)\b", words):
            start = end = None
        else:
            raise Clarify("I can show the current closing balances or movements for a date range. Which would you like?")
    if status and intent != "transfer":
        raise Clarify("A status filter is available for transfer requests. Ask for pending or confirmed transfers.")
    ranking = None
    availability = None
    if intent == "stock":
        if re.search(r"\b(?:highest|most)\b", words):
            ranking = "highest"
        elif re.search(r"\b(?:lowest|least)\b", words):
            ranking = "lowest"
        if ranking and len(entities["product"]) != 1:
            raise Clarify("Which product should I compare across warehouses?")
        if re.search(r"\b(?:out of stock|zero stock)\b", words):
            availability = "out"
        elif warehouse_listing and re.search(r"\bin stock\b", words):
            availability = "in"
    if (between or (source and destination)) and intent != "transfer":
        raise Clarify("Ask for transfers when specifying a source and destination warehouse.")
    if intent != "transfer" and re.search(r"\b(?:to warehouseentity|from warehouseentity to)\b", words):
        raise Clarify("Ask for transfers when specifying a destination warehouse.")
    if (source or destination) and intent == "transfer" and len(entities["warehouse"]) > len({source, destination} - {None}):
        raise Clarify("Use one source and one destination warehouse per transfer question.")
    if re.search(r"\bbetween (?:warehouse )?warehouseentity\b", words):
        raise Clarify("To look up transfers between warehouses, enter both full warehouse names.")

    kinds = None
    explicit_kind = re.search(r"\b(office return|market return|primary|secondary|opening|returns?)\b", words)
    if explicit_kind and intent == "movement":
        kinds = {explicit_kind[1].rstrip("s")}
    elif inbound or outbound:
        kinds = {
            kind for kind, sign in StockService.SIGN.items()
            if kind != "opening" and ((inbound and sign > 0) or (outbound and sign < 0))
        }
    if transfers and transfers[0] in {"office return", "market return"}:
        kinds = {transfers[0]}
        if status and status[1] == "pending":
            kinds = {"office return"}

    ignored = set(
        "after before between came completed confirmed date dates different dispatch dispatched dispatches during exists items "
        "history highest incoming inbound least left lowest market most movement movements opening outgoing outbound pending period "
        "posted primary productentity range received receipt receipts return returns secondary sent shipped since through transfer "
        "stocked transferred transfers until warehouseentity warehousewise week went where yesterday zero level levels".split()
    ) | {"office", "hand", "stockin", "stockout"}
    unknown = [word for word in words.split() if word not in FILLER | ignored]
    if unknown:
        raise Clarify(f'I couldn’t resolve “{" ".join(unknown)}”. Check the name or barcode and try again.')
    if not (start or end) and re.search(r"\b(?:after|before|between|since|until|during|last|week|month|year|date range)\b", words):
        raise Clarify("Please specify the date range, for example last 7 days or YYYY-MM-DD to YYYY-MM-DD.")
    if intent == "transfer" and re.search(r"\b(?:how much|how many|total|summary)\b", words):
        raise Clarify("Transfers can have both an outbound and an inbound entry. Ask to list transfers to see their individual quantities.")

    return Question(
        intent=intent,
        product_ids=entities["product"],
        warehouse_ids=entities["warehouse"],
        start=start,
        end=end,
        movement_types=kinds,
        summary=not warehouse_listing and bool(re.search(r"\b(?:total|summary|how (?:much|many))\b", words)),
        source=source,
        destination=destination,
        transfer_status=status[1] if status else None,
        between_warehouses=between,
        by_warehouse=bool(re.search(r"\b(?:(?:by|per|each) warehouse|warehouse\s*wise)\b", words)),
        ranking=ranking,
        availability=availability,
    )


def restrict(qs, question, product_field=None):
    if product_field and question.product_ids:
        qs = qs.filter(**{f"{product_field}__in": question.product_ids})
    if question.start:
        qs = qs.filter(date__gte=question.start)
    if question.end:
        qs = qs.filter(date__lte=question.end)
    return qs


def cell_quantity(value):
    return str(value) if value is not None else None


def table(title, columns, query, offset, format_row):
    records = list(query[offset:offset + PAGE_SIZE + 1])
    return {
        "title": title,
        "columns": columns,
        "rows": [format_row(row) for row in records[:PAGE_SIZE]],
        "has_more": len(records) > PAGE_SIZE,
    }


def stock_answer(question, outlets, offset):
    stocks = OutletStock.objects.filter(outlet_id__in=outlets).select_related("product", "outlet")
    stocks = restrict(stocks, question, "product_id").order_by("outlet__name", "product__name", "pk")
    if question.availability:
        comparison = "gt" if question.availability == "in" else "lte"
        stocks = stocks.filter(**{f"current_stock__{comparison}": 0})
    if question.ranking:
        order = F("current_stock").desc() if question.ranking == "highest" else F("current_stock").asc()
        stocks = stocks.annotate(stock_rank=Window(Rank(), order_by=order)).filter(stock_rank=1)
    if question.summary and not (question.product_ids or question.by_warehouse or question.warehouse_ids or question.availability):
        grouped = stocks.order_by().values("product__name", "product__barcode").annotate(quantity=Sum("current_stock"))
        return [table(
            "Total by product", ["Product", "Barcode", "Quantity"],
            grouped.order_by("product__name", "product__barcode"), offset,
            lambda row: [row["product__name"], row["product__barcode"], cell_quantity(row["quantity"])],
        )]
    records = list(stocks.annotate(
        product_total=Window(Sum("current_stock"), partition_by=[F("product_id")])
    )[offset:offset + PAGE_SIZE + 1])
    rows = records[:PAGE_SIZE]
    totals = {
        row.product_id: [row.product.name, row.product.barcode, cell_quantity(row.product_total)]
        for row in rows
    }
    result = {
        "title": "Current stock",
        "columns": ["Product", "Barcode", "Warehouse", "Quantity"],
        "rows": [[row.product.name, row.product.barcode, row.outlet.name, cell_quantity(row.current_stock)] for row in rows],
        "has_more": len(records) > PAGE_SIZE,
    }
    if not question.product_ids or question.ranking:
        return [result]
    return [{"title": "Total by product", "columns": ["Product", "Barcode", "Quantity"], "rows": list(totals.values()), "has_more": False}, result]


def ledger_answer(question, outlets, offset):
    rows = restrict(StockTransaction.objects.filter(outlet_id__in=outlets), question, "product_id")
    rows = rows.alias(recorded_type=Lower(Trim("type")))
    if question.movement_types is not None:
        rows = rows.filter(recorded_type__in=question.movement_types)
    if question.intent == "transfer":
        rows = rows.filter(
            Q(transferred_from__isnull=False) & ~Q(transferred_from="")
            | Q(transferred_to__isnull=False) & ~Q(transferred_to="")
            | Q(recorded_type__in=("office return", "market return", "transfer"))
        )
        if question.source:
            rows = rows.filter(
                Q(transferred_from=question.source)
                | Q(outlet__name=question.source, transferred_to__isnull=False) & ~Q(transferred_to="")
            )
        if question.destination:
            rows = rows.filter(
                Q(transferred_to=question.destination)
                | Q(outlet__name=question.destination, transferred_from__isnull=False) & ~Q(transferred_from="")
            )
        if question.between_warehouses:
            first, second = question.between_warehouses
            rows = rows.filter(
                Q(outlet__name=first) & (Q(transferred_from=second) | Q(transferred_to=second))
                | Q(outlet__name=second) & (Q(transferred_from=first) | Q(transferred_to=first))
            )

    if question.summary and question.intent == "movement":
        fields = ["product__name", "product__barcode", "type"]
        columns = ["Product", "Barcode", "Type"]
        if question.by_warehouse:
            fields.append("outlet__name")
            columns.append("Warehouse")
        result = rows.order_by().values(*fields).annotate(quantity=Sum("quantity")).order_by(*fields)
        return [table(
            "Movement totals by warehouse" if question.by_warehouse else "Movement totals by product and type",
            [*columns, "Quantity"],
            result, offset,
            lambda row: [*(row[field] for field in fields), cell_quantity(row["quantity"])],
        )]
    return [table(
        "Posted warehouse transfer entries" if question.intent == "transfer" else "Posted stock movements",
        ["Date", "Product", "Barcode", "Warehouse", "Type", "Quantity", "Reference", "From", "To"],
        rows.select_related("product", "outlet").order_by("-date", "-pk"), offset,
        lambda row: [
            row.date, row.product.name, row.product.barcode, row.outlet.name, row.type,
            cell_quantity(row.quantity), row.invoice_no,
            row.transferred_from or (row.outlet.name if row.transferred_to else None),
            row.transferred_to or (row.outlet.name if row.transferred_from else None),
        ],
    )]


def transfer_requests(question, outlets, offset):
    # Product conversions record their pairing on request items. Warehouse transfers
    # record the two stock entries, or the request itself while it is pending.
    orders = OrderRequest.objects.filter(
        Q(outlet_id__in=outlets) | Q(transfer_to_outlet_id__in=outlets)
    )
    if question.transfer_status == "pending":
        orders = orders.filter(
            type__in=question.movement_types or ("transfer", "office return"),
            status=OrderRequest.Status.PENDING,
        )
    else:
        orders = orders.filter(type="transfer", status=OrderRequest.Status.CONFIRMED)
    if question.source:
        orders = orders.filter(outlet__name=question.source)
    if question.destination:
        orders = orders.filter(transfer_to_outlet__name=question.destination)
    if question.between_warehouses:
        first, second = question.between_warehouses
        orders = orders.filter(
            Q(outlet__name=first, transfer_to_outlet__name=second)
            | Q(outlet__name=second, transfer_to_outlet__name=first)
        )
    rows = OrderRequestItem.objects.filter(order_request__in=restrict(orders, question))
    if question.product_ids:
        rows = rows.filter(
            Q(product_id__in=question.product_ids) | Q(from_product_id__in=question.product_ids)
            | Q(to_product_id__in=question.product_ids)
        )
    rows = rows.select_related(
        "order_request__outlet", "order_request__transfer_to_outlet", "product", "from_product", "to_product",
    ).order_by("-order_request__date", "-order_request_id", "pk")

    def format_row(row):
        order = row.order_request
        product = row.from_product or row.product
        return [
            order.date, str(product) if product else None, str(row.to_product) if row.to_product else None,
            order.outlet.name, order.transfer_to_outlet.name if order.transfer_to_outlet_id else None,
            cell_quantity(row.quantity or row.new_stock or row.quantity),
            order.transfer_no or order.invoice_no, order.status,
        ]

    return table(
        "Pending transfer requests" if question.transfer_status == "pending" else "Confirmed product conversions",
        ["Date", "Product", "To product", "Warehouse", "To warehouse", "Quantity", "Reference", "Status"],
        rows, offset, format_row,
    )


def inventory_scope(user):
    if user.deleted_at:
        raise PermissionDenied("Your account is inactive.")
    all_outlets = dict(Outlet.objects.values_list("pk", "name"))
    if user.is_superuser or user.role == User.Role.ADMIN:
        permitted = all_outlets
    else:
        permitted = {pk: name for pk, name in all_outlets.items() if name == (user.outlet or "").strip()}
        if not permitted:
            raise PermissionDenied("Your account needs a warehouse assignment to use the inventory assistant.")
    return all_outlets, permitted


def local_inventory_date():
    return timezone.localdate(timezone=ZoneInfo("Asia/Dhaka"))


def resolve_question(message, products, all_outlets, today, previous_question=""):
    time_words, start, end = extract_dates(message, today)
    follow_up = (start or end) and re.fullmatch(
        r"(?:(?:what about|how about|and|for|then) )?period",
        normalize(time_words),
    )
    if not follow_up:
        return parse_question(message, products, all_outlets, today), False
    if not previous_question:
        raise Clarify("What product, warehouse, or movement would you like me to look up for that period?")
    question = parse_question(previous_question, products, all_outlets, today)
    if question.intent == "stock":
        raise Clarify("I can show the current closing balances or look up movements for that period.")
    return replace(question, start=start, end=end), True


def display_quantity(value):
    amount = Decimal(value)
    text = format(amount, ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {'pc' if amount == 1 else 'pcs'}"


def movement_label(kind):
    return {
        "primary": "Stock in",
        "secondary": "Stock out",
        "office return": "Office return (stock out)",
        "market return": "Market return (stock in)",
        "return": "Return (stock in)",
        "opening": "Opening stock",
    }.get(kind.casefold().strip(), kind)


def describe_inventory(question, tables, scope, period, products, offset):
    names = [name for pk, name, _ in products if pk in question.product_ids]
    subject = f" for {', '.join(names)}" if names else ""
    where = "across all warehouses" if scope == "All warehouses" else f"in {scope}"
    period_text = f" ({period})" if question.start or question.end else ""
    noun = {
        "stock": "closing-stock records",
        "movement": "posted stock movements",
        "transfer": "transfer records",
    }[question.intent]
    if not any(result["rows"] for result in tables):
        if offset:
            return "There are no further records on this page.", []
        if question.availability == "out":
            return f"I found no recorded out-of-stock products{subject} {where}.", []
        return f"I found no {noun}{subject} {where}{period_text}.", []

    if question.intent == "stock":
        breakdown = defaultdict(list)
        detail = tables[-1]
        if detail["title"] == "Current stock":
            for product, _, outlet, quantity in detail["rows"]:
                breakdown[outlet].append(f"{product} — {display_quantity(quantity)}")
        else:
            for product, _, quantity in detail["rows"]:
                breakdown["Totals by product"].append(f"{product} — {display_quantity(quantity)}")
        sections = [{"heading": place, "items": items} for place, items in breakdown.items()]
        if question.ranking:
            product, _, _, quantity = detail["rows"][0]
            return f"The {question.ranking} recorded stock for {product} {where} is {display_quantity(quantity)}.", sections
        if question.availability == "out":
            return f"Here are the products with zero or negative recorded stock {where}.", sections
        if question.product_ids and len(tables) > 1 and len(tables[0]["rows"]) == 1:
            product, _, quantity = tables[0]["rows"][0]
            return f"{product} has {display_quantity(quantity)} on hand {where}. Here’s the breakdown.", sections
        if len(breakdown) == 1 and detail["title"] == "Current stock" and not (offset or detail["has_more"]):
            place, items = next(iter(breakdown.items()))
            label = "product" if len(items) == 1 else "products"
            return f"Here’s the current closing stock for {len(items)} {label} in {place}.", sections
        return f"Here are the recorded closing balances {where}.", sections

    if question.summary and question.intent == "movement":
        result = tables[0]
        sections = defaultdict(list)
        for product, _, kind, *details in result["rows"]:
            location = f" in {details[0]}" if question.by_warehouse else ""
            sections[product].append(f"{movement_label(kind)}{location} — {display_quantity(details[-1])}")
        return f"Here are the posted movement totals{subject} {where}{period_text}.", [
            {"heading": name, "items": items} for name, items in sections.items()
        ]
    if question.intent == "movement":
        rows = tables[0]["rows"]
        if len(rows) == 1 and not (offset or tables[0]["has_more"]):
            day, product, _, outlet, kind, quantity, reference, *_ = rows[0]
            when = f" on {day}" if day else ""
            ref = f" (ref. {reference})" if reference else ""
            label = movement_label(kind)
            if label == "Stock in":
                return f"{outlet} received {display_quantity(quantity)} of {product}{when}{ref}.", []
            if label == "Stock out":
                return f"{outlet} issued {display_quantity(quantity)} of {product}{when}{ref}.", []
            return f"{outlet} recorded {display_quantity(quantity)} of {product}{when}{ref} as {label.lower()}.", []
        if 1 < len(rows) <= 6 and not (offset or tables[0]["has_more"]):
            sections = defaultdict(list)
            for day, product, _, outlet, kind, quantity, reference, *_ in rows:
                date_text = f"{day} · " if day else ""
                ref_text = f" · Ref {reference}" if reference else ""
                sections[outlet].append(f"{date_text}{product} — {display_quantity(quantity)} · {movement_label(kind)}{ref_text}")
            return f"I found {len(rows)} posted stock movements{subject} {where}{period_text}.", [
                {"heading": name, "items": items} for name, items in sections.items()
            ]
    return f"Here are the {noun}{subject} {where}{period_text}.", []


def query_inventory(question, permitted, products, offset):
    if question.warehouse_ids - permitted.keys():
        raise PermissionDenied("You can query inventory for your assigned warehouse.")
    outlets = question.warehouse_ids or permitted.keys()
    if question.intent == "stock":
        tables = stock_answer(question, outlets, offset)
    elif question.intent == "movement":
        tables = ledger_answer(question, outlets, offset)
    elif question.transfer_status == "pending":
        tables = [transfer_requests(question, outlets, offset)]
    else:
        tables = ledger_answer(question, outlets, offset)
        if question.movement_types is None:
            tables.append(transfer_requests(question, outlets, offset))
    scope = ", ".join(sorted(permitted[pk] for pk in outlets)) if question.warehouse_ids or len(permitted) == 1 else "All warehouses"
    period = "All recorded dates"
    if question.start and question.end:
        period = str(question.start) if question.start == question.end else f"{question.start} through {question.end}"
    elif question.start or question.end:
        period = f"From {question.start}" if question.start else f"Through {question.end}"
    message, sections = describe_inventory(question, tables, scope, period, products, offset)
    has_rows = any(result["rows"] for result in tables)
    return {
        "kind": "inventory",
        "message": message,
        "sections": sections,
        "scope": scope,
        "period": None if question.intent == "stock" else period,
        "as_of": timezone.now(),
        "tables": tables if has_rows else [],
        "has_more": any(result["has_more"] for result in tables),
        "collapse_records": bool(sections) or (
            question.intent == "movement" and len(tables[0]["rows"]) == 1
            and not (offset or tables[0]["has_more"])
        ),
        "note": (
            "A transfer can have an entry at each warehouse."
            if has_rows and question.intent == "transfer" and question.transfer_status != "pending"
            else None
        ),
    }
