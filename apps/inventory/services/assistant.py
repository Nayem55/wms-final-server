import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Case, Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value, Window, When
from django.db.models.functions import Coalesce, Lower, Rank, Trim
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
    "Ask about current or past stock balances, stock movements, stock in, stock out, transfers, "
    "pending entries, movement values, or who moved stock. Use the full product or warehouse name, "
    "or a product barcode. For dates, try today, last 7 days, September, or a range like "
    "2026-01-01 to 2026-01-31."
)
# Month names ("in September", "September 2025") resolve to a full-month range.
MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
MONTH_PATTERN = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(\d{4}))?\b"
)
# "running out", "low stock", … asks which balances are the smallest right now.
LOW_STOCK_PATTERN = (
    r"\b(?:running\s+(?:out|low|down)|run(?:ning)?\s+low|about\s+to\s+run\s+out|"
    r"low\s+stock|stock\s+low|getting\s+low|nearly\s+out|almost\s+out|"
    r"close\s+to\s+out|running\s+short|depleted|exhausted)\b"
)
FILLER = set(
    (
        "a about across all an and any are as at available balance balances by can check closing current currently data "
        "details display do does each for from give had has have how i in info information inventory is last "
        "list many me month much my now of on our out per please product products quantity quantities records "
        "report remaining show stock summary tell the their there times to today total transaction transactions "
        "units was warehouse warehouses we what whats were which with wise you "
        # Common function words and stock-question vocabulary so natural phrasing
        # reaches the parser instead of failing the unknown-word gate.
        "again ago already also am answer asked before being beyond called comes could did do doing done "
        "either else enough especially etc every everybody everyone everything exactly except far first "
        "following get gets give given go goes going got having he her here hers him his however if inside "
        "instead into its itself just keep let like likely look looking made maybe might mine more most much "
        "must myself near need needs never new nobody none nor not nothing now off often once only other "
        "others otherwise our ours ourselves out outside over perhaps put quite rather really said same "
        "second several she should since so somebody someone something sometimes soon such take than that "
        "them themselves then there therefore these thing things those through throughout together too under "
        "until up upon us use used using very via way well were whether while who whom whose why will with "
        "within without would yet you your yours yourself "
        "value values worth money cost costs price prices valuation dp tp "
        "user users handled operator operators staff employee employees person people "
        "party parties customer customers supplier suppliers vendor vendors client clients "
        "average averages avg mean per rate trend trends turnover "
        "when where adjustment adjustments adjusted corrections corrected reversals reversed "
        "shortages excess write awaiting unposted draft entries entry recent recently latest newest oldest "
        "move moved moves moving userentity partyentity "
        "happen happened happens know knew known understand understood wondering anything"
    ).split()
)
# Words that must never be swallowed as part of a captured person or party name.
NAME_STOP = set(
    "in at for from to on during over under between within without of and or nor but if then than "
    "this that these those the a an any all each every both some no not none "
    "today yesterday tomorrow week weeks month months year years day days date dates period range "
    "ago since until before after through while total totals summary average averages avg mean rate "
    "per wise kind kinds type types product products item items stock stocks inventory balance balances "
    "movement movements transaction transactions transfer transfers pending confirmed posted completed "
    "status warehouse warehouses store stores outlet outlets location locations place places "
    "region regions zone zones area areas route routes territory territories "
    "customer customers supplier suppliers vendor vendors client clients party parties dealer dealers "
    "service services user users person people staff employee employees operator operators "
    "worker workers who whom whose value values worth money cost costs price prices "
    "quantity quantities qty amount amounts highest lowest most least best better "
    "entry entries record records history opening return returns primary secondary "
    "adjustment adjustments grade category categories level levels shift shifts team teams "
    "handled made done by via with as is was were be been being "
    "recent recently latest newest oldest "
    "entity userentity partyentity".split()
)
# Words the parser explains on its own; anything else fails with "I couldn't resolve …".
IGNORED = set(
    (
        "after before between came completed confirmed date dates different dispatch dispatched dispatches during exists items "
        "history highest incoming inbound least left lowest market most movement movements opening outgoing outbound pending period "
        "posted primary productentity range received receipt receipts return returns secondary sent shipped since through transfer "
        "stocked transferred transfers until warehouseentity warehousewise week went where yesterday zero level levels "
        "office hand stockin stockout "
        # New modifiers: values, attribution, averages, adjustments, statuses.
        "value values worth money cost costs price prices valuation dp tp "
        "user users whom handled operator operators staff employee employees person people "
        "party parties customer customers supplier suppliers vendor vendors client clients "
        "average averages avg mean rate per day trend trends turnover "
        "when where who whose adjustment adjustments adjusted corrections corrected reversals reversed "
        "shortages excess write offs awaiting unposted draft entries entry recent recently latest newest oldest "
        "move moved moves moving userentity partyentity "
        "approval approvals approved waiting review reviews may"
    ).split()
)
# Free-form StockTransaction types that are not in StockService.SIGN, matched by stem.
EXTRA_KINDS = {
    "adjustment": "adjust", "adjustments": "adjust", "adjusted": "adjust", "adjusting": "adjust",
    "correction": "correct", "corrections": "correct", "corrected": "correct",
    "reversal": "revers", "reversals": "revers", "reversed": "revers", "reversing": "revers",
    "write off": "write", "writeoff": "write", "writeoffs": "write",
    "shortage": "short", "shortages": "short",
    "excess": "excess", "excesses": "excess",
}
ADJUST_PATTERN = (
    r"\b(?:adjustments?|adjusted|adjusting|corrections?|corrected|reversals?|reversed|"
    r"write\s?offs?|shortages?|excess(?:es)?)\b"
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
    show_value: bool = False
    show_user: bool = False
    show_party: bool = False
    by_user: str | None = None
    by_party: str | None = None
    averaging: bool = False
    type_like: str | None = None
    latest: bool = False
    low_stock: bool = False


def normalize(value):
    value = re.sub(r"(?<=\w)['’]s\b", "", value.casefold())
    return " ".join(re.findall(r"[^\W_]+", value))


def as_of_date(question):
    """Closing-balance date for a historical stock question, else None."""
    if question.intent != "stock" or question.transfer_status == "pending":
        return None
    return question.end or question.start


# "last movement" / "most recent" means the newest record, while "last week" is a
# period (extract_dates removes periods before this pattern ever sees them).
LATEST_PATTERN = r"\b(?:most\s+recent|latest|\blast\b(?!\s+(?:\d+\s*days?|week|month|year|night|hour|minute)))"


def latest_asked(text):
    """True when the text asks for the newest record rather than a date range."""
    return bool(re.search(LATEST_PATTERN, normalize(text)))


def month_hits(message):
    """Month-name mentions as (name, year) pairs; bare "may" needs date context.

    "may" is a common modal verb, so it only counts as a month when a date
    preposition precedes it or a year follows it.
    """
    hits = []
    for match in MONTH_PATTERN.finditer(message):
        name, year = match.group(1), match.group(2)
        if name == "may" and not year:
            prefix = message[:match.start()]
            if not re.search(r"\b(?:in|during|of|for|this|last|from|since|until|before|after|through)\s+$", prefix):
                continue
        hits.append((name, int(year) if year else None))
    return hits


def month_last_day(name, year):
    if MONTHS[name] == 12:
        return date(year, 12, 31)
    return date(year, MONTHS[name] + 1, 1) - timedelta(days=1)


def month_span(hits, today):
    """First day of the first mentioned month through the last day of the last one.

    A month without a year resolves to its most recent occurrence up to today,
    so "in September" during December 2026 means September 2026. Mentioned
    months are answered in chronological order ("February and January" means
    January through February), except a bare December → January pair, which
    rolls into the new year ("December and January" in December 2026 means
    2026-12-01 through 2027-01-31).
    """
    if len(hits) > 3:
        raise Clarify("Please give one date or one inclusive date range.")

    def resolve(name, year):
        if year:
            return year
        return today.year - 1 if date(today.year, MONTHS[name], 1) > today else today.year

    spans = []
    for name, year in hits:
        resolved = resolve(name, year)
        spans.append([date(resolved, MONTHS[name], 1), month_last_day(name, resolved)])
    if (
        len(hits) == 2
        and MONTHS[hits[0][0]] == 12
        and MONTHS[hits[1][0]] == 1
        and hits[0][1] is None
        and hits[1][1] is None
        and spans[1][1] < spans[0][0]
    ):
        # Bare "december and january" said in December rolls into the new year.
        spans[1] = [
            date(spans[1][0].year + 1, 1, 1),
            month_last_day(hits[1][0], spans[1][0].year + 1),
        ]
    spans.sort()
    return spans[0][0], spans[-1][1]


def capture_people(words):
    """Mask a person or party name that follows a by/user or party/customer prefix.

    Returns (masked words, user, party). The prefix word stays in place so the
    show_user / show_party flags still fire; only the name tokens are masked.
    """
    tokens = words.split()
    user = party = None
    out = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        kind = None
        if token in ("by", "user", "users"):
            kind = "user"
        elif token in (
            "party", "parties", "customer", "customers", "supplier", "suppliers",
            "vendor", "vendors", "client", "clients",
        ):
            kind = "party"
        if kind and (kind == "user" and user is None or kind == "party" and party is None):
            picked = []
            j = i + 1
            while j < len(tokens) and len(picked) < 4:
                candidate = tokens[j]
                if (
                    candidate in NAME_STOP
                    or re.fullmatch(r"(?:product|warehouse)ref\d+", candidate)
                    or not re.search(r"[a-z]", candidate)
                ):
                    break
                picked.append(candidate)
                j += 1
            if picked:
                if kind == "user":
                    user = " ".join(picked)
                    out.append((token, "userentity"))
                else:
                    party = " ".join(picked)
                    out.append((token, "partyentity"))
                i = j
                continue
        out.append((token, token))
        i += 1
    return " ".join(masked for _, masked in out), user, party


def format_number(value):
    """Plain grouped number without units, for value columns."""
    if value is None:
        return None
    text = format(Decimal(value), ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def extract_dates(message, today):
    message = re.sub(r"\b(today|yesterday)['’]s\b", r"\1", message.casefold())
    hits = month_hits(message)
    span = month_span(hits, today) if hits else None
    if hits:
        # Drop the month wording (and any redundant period word) before the
        # entity and unknown-word checks see the message.
        message = MONTH_PATTERN.sub(" period ", message)
        message = re.sub(PERIOD_PATTERN, " period ", message)
    ranges = re.findall(
        rf"\b({DATE_PATTERN})\s*(?:to|through|and|–|—|\.\.)\s*({DATE_PATTERN})\b", message
    )
    explicit = re.findall(rf"\b{DATE_PATTERN}\b", message)
    periods = re.findall(PERIOD_PATTERN, message)
    if explicit:
        try:
            explicit_dates = [date.fromisoformat(value) for value in explicit]
        except ValueError:
            raise Clarify("Please enter valid dates in YYYY-MM-DD format.") from None
        if periods and not (len(explicit_dates) == 1 and explicit_dates[0] == today):
            # "from 2026-11-01 to 2026-11-30 last month" — the explicit range wins.
            periods = []
        elif periods:
            # "last month (today is 2026-12-13)" — the period wins over the gloss.
            explicit = []
            message = re.sub(rf"\b{DATE_PATTERN}\b", " ", message)
    if len(explicit) > 2 or len(periods) > 1:
        raise Clarify("Please give one date or one inclusive date range.")
    if explicit:
        dates = explicit_dates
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
        message = re.sub(PERIOD_PATTERN, " ", message)  # drop redundant period words
        return message, start, end
    if span:
        # An explicit date wins over a month name; otherwise the month is the range.
        return message, span[0], span[1]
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
    words, by_user, by_party = capture_people(words)
    low_stock = bool(re.search(LOW_STOCK_PATTERN, words))
    if low_stock:
        words = re.sub(LOW_STOCK_PATTERN, " ", words)
    # "Which warehouse has the most Product B?" compares warehouses, not products.
    warehouse_compare = bool(re.search(
        r"\b(?:which|what|in which) warehouses?\b|\bwarehouses?\s+(?:has|have|with|holds?|stocks?)\b",
        words,
    )) and bool(re.search(r"\b(?:most|highest|least|lowest|biggest|smallest|largest|top|best)\b", words))
    # "Anything waiting for approval?" is the pending queue across all warehouses.
    approval = bool(re.search(r"\bapprovals?\b|\bunapproved\b", words))
    # "Show me everything you have" is the full current-stock listing.
    everything = bool(re.search(r"\beverything\b", words))
    transfers = re.search(r"\b(?:transfer(?:red|s)?|office return|market return)\b", words)
    inbound = re.search(r"\b(?:stock\s*in(?! (?:warehouse )?warehouseentity\b)|came in|received|receipts?|inbound|incoming|primary)\b", words)
    outbound = re.search(r"\b(?:stock\s*out|stock in (?:and )?out|went out|sent out|shipped|dispatch(?:es|ed)?|outbound|outgoing|secondary)\b", words)
    movement = re.search(
        r"\b(?:movements?|mov(?:e|ed|es|ing)|transactions?|history|opening|returns?|activit(?:y|ies))\b",
        words,
    )
    adjust = re.search(ADJUST_PATTERN, words)
    warehouse_listing = re.search(
        r"\b(?:how many (?:different )?products|what (?:products|items)|which (?:products|items)|list (?:the )?(?:products|items))\b",
        words,
    )
    inventory = warehouse_listing or re.search(r"\b(?:stock|stocked|inventory|balance|on hand|available|left)\b", words) or (
        entities["product"] and re.search(r"\bhow (?:many|much)\b", words)
    ) or low_stock or warehouse_compare or approval or everything
    source = next(iter(route["from"]), None)
    destination = next(iter(route["to"]), None)
    between = route.get("between")
    status = re.search(r"\b(pending|confirmed|posted|completed)\b", words)
    if approval and not status:
        status = ("approval", "pending")
    if re.search(r"\bproduct a\b|\b(?:for|of) product\s*$", words):
        raise Clarify("Which product? Enter its full name or barcode.")
    if re.search(r"\b(?:in|at|from|to) warehouse\s*$", words):
        raise Clarify("Which warehouse? Enter its full name.")
    if transfers:
        intent = "transfer"
    elif adjust:
        intent = "movement"
    elif warehouse_listing and re.search(r"\b(?:in stock|out of stock)\b", words):
        intent = "stock"
    elif inbound or outbound or movement:
        intent = "movement"
    elif inventory:
        intent = "stock"
    else:
        raise Clarify(HELP)

    # "last movement" / "when did it last happen" asks for the newest record,
    # not for a date range.
    latest = bool(re.search(LATEST_PATTERN, words)) and intent in ("movement", "transfer")

    # A date on a stock question asks for the closing balance as of that day;
    # "stock today" simply means the current balance.
    if intent == "stock" and (start or end) and not status:
        if start == today == end:
            start = end = None
    if status and intent == "transfer":
        pass  # pending vs confirmed is handled through transfer_status.
    elif status and status[1] == "pending":
        pass  # pending entries are valid for any intent.
    elif status and intent == "stock":
        raise Clarify(
            "Closing balances are always current. Ask for pending stock entries or posted movements instead."
        )
    # movement with posted/completed/confirmed needs no filter: the ledger only holds posted rows.
    ranking = None
    availability = None
    recent = re.search(r"\b(?:recent|recently|latest|newest|oldest)\b", words)
    if intent == "stock":
        if re.search(r"\b(?:highest|most)\b", words) and not recent:
            ranking = "highest"
        elif re.search(r"\b(?:lowest|least)\b", words):
            ranking = "lowest"
        if ranking and len(entities["product"]) != 1 and not warehouse_compare:
            raise Clarify("Which product should I compare across warehouses?")
        if re.search(r"\b(?:out of stock|zero stock)\b", words):
            availability = "out"
        elif warehouse_listing and re.search(r"\bin stock\b", words):
            availability = "in"
    elif intent in ("movement", "transfer"):
        if re.search(r"\b(?:highest|most)\b", words) and not recent:
            ranking = "highest"
        elif re.search(r"\b(?:lowest|least)\b", words):
            ranking = "lowest"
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
    type_like = None
    if adjust and intent == "movement" and kinds is None:
        matched = adjust[0].replace("-", " ")
        type_like = EXTRA_KINDS.get(matched, matched)

    show_value = bool(re.search(r"\b(?:value|values|worth|money|cost|costs|price|prices|valuation|dp|tp)\b", words))
    show_user = bool(
        re.search(r"\b(?:who|whom|user|users|handled|operator|operators|staff|employee|employees|person|people)\b", words)
    ) or bool(by_user)
    show_party = bool(
        re.search(r"\b(?:party|parties|customer|customers|supplier|suppliers|vendor|vendors|client|clients)\b", words)
    ) or bool(by_party)
    averaging = bool(re.search(r"\b(?:average|averages|avg|mean|per day)\b", words))
    if by_user or by_party:
        if intent == "stock":
            raise Clarify(
                "User and party filters apply to stock movements, not to closing balances. "
                "Ask for movements instead."
            )
        show_user = show_user or bool(by_user)
        show_party = show_party or bool(by_party)
    if averaging:
        if intent == "stock":
            raise Clarify(
                "I can show closing balances or average movements. Ask for average stock in or stock out instead."
            )
    value_of = bool(re.search(r"\b(?:value|values|worth|costs?|prices?)\s+of\b", words))
    summary = not warehouse_listing and bool(re.search(r"\b(?:total|summary|how (?:much|many))\b", words))
    if value_of or low_stock:
        summary = True  # "value of movements" / "products running out" ask for totals
    if latest:
        summary = False  # the newest record itself, not totals
    if ranking and intent in ("movement", "transfer"):
        summary = True
    if averaging and intent in ("movement", "transfer"):
        summary = True
    by_warehouse = bool(re.search(r"\b(?:(?:by|per|each) warehouse|warehouse\s*wise)\b", words)) or bool(
        ranking and re.search(r"\b(?:which|what) warehouse\b", words)
    )

    unknown = [word for word in words.split() if word not in FILLER | IGNORED]
    if unknown:
        raise Clarify(f'I couldn’t resolve “{" ".join(unknown)}”. Check the name or barcode and try again.')
    if not (start or end) and re.search(
        r"\b(?:after|before|since|until|during|week|month|year|date range)\b"
        # English "between warehouses" is not a date range; a real date range
        # has already produced start/end above.
        r"|\bbetween(?!\s+(?:warehouse|store|outlet|location|shop|branch|site)s?(?:entity)?\b)",
        words,
    ):
        raise Clarify("Please specify the date range, for example last 7 days or YYYY-MM-DD to YYYY-MM-DD.")

    return Question(
        intent=intent,
        product_ids=entities["product"],
        warehouse_ids=entities["warehouse"],
        start=start,
        end=end,
        movement_types=kinds,
        summary=summary,
        source=source,
        destination=destination,
        transfer_status=status[1] if status else None,
        between_warehouses=between,
        by_warehouse=by_warehouse,
        ranking=ranking,
        availability=availability,
        show_value=show_value,
        show_user=show_user,
        show_party=show_party,
        by_user=by_user,
        by_party=by_party,
        averaging=averaging,
        type_like=type_like,
        latest=latest,
        low_stock=low_stock,
    )


def restrict(qs, question, product_field=None, *, use_dates=True):
    if product_field and question.product_ids:
        qs = qs.filter(**{f"{product_field}__in": question.product_ids})
    if use_dates and question.start:
        qs = qs.filter(date__gte=question.start)
    if use_dates and question.end:
        qs = qs.filter(date__lte=question.end)
    return qs


def annotate_closing(stocks, as_of, with_value=False):
    """Add the closing balance as of a past date to OutletStock rows.

    closing = current balance minus everything posted after the date, using the
    same type signs StockService applies when it moves stock.
    """
    sign = Case(
        *[When(type__in=kinds, then=Value(direction)) for kinds, direction in (
            ([kind for kind, step in StockService.SIGN.items() if step > 0], 1),
            ([kind for kind, step in StockService.SIGN.items() if step < 0], -1),
        )],
        default=Value(0),
        output_field=DecimalField(),
    )

    def future_delta(field):
        return Subquery(
            StockTransaction.objects.filter(
                outlet_id=OuterRef("outlet_id"),
                product_id=OuterRef("product_id"),
                date__gt=as_of,
            )
            .annotate(signed=F("quantity") * field * sign)
            .values("outlet_id", "product_id")
            .annotate(total=Sum("signed"))
            .values("total"),
            output_field=DecimalField(),
        )

    stocks = stocks.annotate(
        closing=F("current_stock") - Coalesce(future_delta(Value(1)), Value(Decimal("0")))
    )
    if with_value:
        stocks = stocks.annotate(
            closing_dp=F("current_stock_value_dp")
            - Coalesce(future_delta(F("dp")), Value(Decimal("0"))),
            closing_tp=F("current_stock_value_tp")
            - Coalesce(future_delta(F("tp")), Value(Decimal("0"))),
        )
    return stocks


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
    stocks = restrict(stocks, question, "product_id", use_dates=False)
    as_of = as_of_date(question)
    if as_of:
        stocks = annotate_closing(stocks, as_of, with_value=question.show_value)
    qty = "closing" if as_of else "current_stock"
    if question.low_stock:
        stocks = stocks.order_by(qty, "outlet__name", "product__name", "pk")
    else:
        stocks = stocks.order_by("outlet__name", "product__name", "pk")
    if question.availability:
        comparison = "gt" if question.availability == "in" else "lte"
        stocks = stocks.filter(**{f"{qty}__{comparison}": 0})
    if question.ranking:
        if question.by_warehouse and not question.product_ids:
            # "Which warehouse has the most stock?" — rank warehouses by total on hand.
            grouped = (
                stocks.order_by()
                .values("outlet__name")
                .annotate(quantity=Sum(qty))
                .annotate(stock_rank=Window(Rank(), order_by=(
                    F("quantity").desc() if question.ranking == "highest" else F("quantity").asc()
                )))
                .filter(stock_rank=1)
            )
            ordering = F("quantity").desc() if question.ranking == "highest" else F("quantity")
            return [table(
                "Highest stock by warehouse" if question.ranking == "highest" else "Lowest stock by warehouse",
                ["Warehouse", "Quantity"],
                grouped.order_by(ordering), offset,
                lambda row: [row["outlet__name"], cell_quantity(row["quantity"])],
            )]
        order = F(qty).desc() if question.ranking == "highest" else F(qty).asc()
        stocks = stocks.annotate(stock_rank=Window(Rank(), order_by=order)).filter(stock_rank=1)
    if question.summary and not (question.product_ids or question.by_warehouse or question.warehouse_ids or question.availability):
        product_order = (
            ("quantity", "product__name") if question.low_stock
            else ("product__name", "product__barcode")
        )
        grouped = stocks.order_by().values("product__name", "product__barcode")
        if question.show_value:
            value_dp = "closing_dp" if as_of else "current_stock_value_dp"
            value_tp = "closing_tp" if as_of else "current_stock_value_tp"
            grouped = grouped.annotate(
                quantity=Sum(qty), value_dp=Sum(value_dp), value_tp=Sum(value_tp),
            )
            return [table(
                "Total by product", ["Product", "Barcode", "Quantity", "Value (DP)", "Value (TP)"],
                grouped.order_by(*product_order), offset,
                lambda row: [
                    row["product__name"], row["product__barcode"], cell_quantity(row["quantity"]),
                    format_number(row["value_dp"]), format_number(row["value_tp"]),
                ],
            )]
        grouped = grouped.annotate(quantity=Sum(qty))
        return [table(
            "Total by product", ["Product", "Barcode", "Quantity"],
            grouped.order_by(*product_order), offset,
            lambda row: [row["product__name"], row["product__barcode"], cell_quantity(row["quantity"])],
        )]
    records = list(stocks.annotate(
        product_total=Window(Sum(qty), partition_by=[F("product_id")])
    )[offset:offset + PAGE_SIZE + 1])
    rows = records[:PAGE_SIZE]
    totals = {
        row.product_id: [row.product.name, row.product.barcode, cell_quantity(row.product_total)]
        for row in rows
    }

    def detail_row(row):
        quantity = row.closing if as_of else row.current_stock
        cells = [row.product.name, row.product.barcode, row.outlet.name, cell_quantity(quantity)]
        if question.show_value:
            if as_of:
                cells += [format_number(row.closing_dp), format_number(row.closing_tp)]
            else:
                cells += [
                    format_number(row.current_stock_value_dp),
                    format_number(row.current_stock_value_tp),
                ]
        return cells

    columns = ["Product", "Barcode", "Warehouse", "Quantity"]
    if question.show_value:
        columns += ["Value (DP)", "Value (TP)"]
    title = f"Closing stock as of {as_of}" if as_of else "Current stock"
    if question.low_stock:
        title += " — lowest first"
    result = {
        "title": title,
        "columns": columns,
        "rows": [detail_row(row) for row in rows],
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
    if question.type_like:
        rows = rows.filter(recorded_type__contains=question.type_like)
    if question.by_user:
        rows = rows.filter(user_name__icontains=question.by_user)
    if question.by_party:
        rows = rows.filter(party_name__icontains=question.by_party)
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

    if question.summary and question.intent in ("movement", "transfer"):
        if question.intent == "transfer":
            # A transfer is recorded at both warehouses; totals count the
            # sending-side entry once so quantities are not doubled.
            rows = rows.exclude(Q(transferred_from__gt="") & Q(transferred_to=""))
        noun = "Transfer" if question.intent == "transfer" else "Movement"
        if question.ranking:
            if question.by_warehouse or question.product_ids:
                fields, columns = ["outlet__name"], ["Warehouse"]
            else:
                fields, columns = ["product__name", "product__barcode"], ["Product", "Barcode"]
            grouped = rows.order_by().values(*fields).annotate(quantity=Sum("quantity"))
            ordering = F("quantity").desc() if question.ranking == "highest" else F("quantity").asc()
            grouped = grouped.annotate(rank=Window(Rank(), order_by=ordering)).filter(rank=1)
            direction = "Highest" if question.ranking == "highest" else "Lowest"
            subject = "transfer" if question.intent == "transfer" else "movement"
            return [table(
                f"{direction} {subject} by {columns[0].lower()}",
                [*columns, "Quantity"],
                grouped.order_by(F("quantity").desc() if question.ranking == "highest" else F("quantity")),
                offset,
                lambda row: [*(row[field] for field in fields), cell_quantity(row["quantity"])],
            )]
        fields = ["product__name", "product__barcode", "type"]
        columns = ["Product", "Barcode", "Type"]
        if question.by_warehouse:
            fields.append("outlet__name")
            columns.append("Warehouse")
        aggregates = {}
        if question.show_value:
            # Value aggregates must be added before "quantity": otherwise the
            # F("quantity") inside them resolves to the quantity aggregate.
            aggregates["value_dp"] = Sum(F("quantity") * F("dp"))
            aggregates["value_tp"] = Sum(F("quantity") * F("tp"))
        aggregates["quantity"] = Sum("quantity")
        if question.averaging:
            aggregates["active_days"] = Count("date", distinct=True)
        grouped = rows.order_by().values(*fields).annotate(**aggregates).order_by(*fields)
        result_columns = [*columns, "Quantity"]
        if question.show_value:
            result_columns += ["Value (DP)", "Value (TP)"]
        if question.averaging:
            result_columns += ["Active days", "Average per day"]

        def summary_row(row):
            cells = [*(row[field] for field in fields), cell_quantity(row["quantity"])]
            if question.show_value:
                cells += [format_number(row["value_dp"]), format_number(row["value_tp"])]
            if question.averaging:
                days = row["active_days"]
                average = (row["quantity"] / days).quantize(Decimal("0.01")) if days else None
                cells += [days, cell_quantity(average)]
            return cells

        if question.averaging:
            title = f"{noun} averages by {'warehouse' if question.by_warehouse else 'product and type'}"
        else:
            title = f"{noun} totals by warehouse" if question.by_warehouse else f"{noun} totals by product and type"
        return [table(title, result_columns, grouped, offset, summary_row)]

    columns = ["Date", "Product", "Barcode", "Warehouse", "Type", "Quantity", "Reference", "From", "To"]
    if question.show_value:
        columns += ["Value (DP)", "Value (TP)"]
    if question.show_user:
        columns += ["User"]
    if question.show_party:
        columns += ["Party"]

    def detail_row(row):
        cells = [
            row.date, row.product.name, row.product.barcode, row.outlet.name, row.type,
            cell_quantity(row.quantity), row.invoice_no,
            row.transferred_from or (row.outlet.name if row.transferred_to else None),
            row.transferred_to or (row.outlet.name if row.transferred_from else None),
        ]
        if question.show_value:
            cells += [format_number(row.quantity * row.dp), format_number(row.quantity * row.tp)]
        if question.show_user:
            cells += [row.user_name or None]
        if question.show_party:
            cells += [row.party_name or None]
        return cells

    detail = rows.select_related("product", "outlet").order_by("-date", "-pk")
    if question.latest:
        # "the last movement" — just the newest matching record.
        newest = list(detail[offset:offset + 1])
        return [{
            "title": "Most recent transfer entry" if question.intent == "transfer" else "Most recent stock movement",
            "columns": columns,
            "rows": [detail_row(row) for row in newest],
            "has_more": False,
        }]
    return [table(
        "Posted warehouse transfer entries" if question.intent == "transfer" else "Posted stock movements",
        columns,
        detail, offset,
        detail_row,
    )]


def request_answer(question, outlets, offset):
    # Product conversions record their pairing on request items. Warehouse transfers
    # record the two stock entries, or the request itself while it is pending.
    orders = OrderRequest.objects.filter(
        Q(outlet_id__in=outlets) | Q(transfer_to_outlet_id__in=outlets)
    )
    if question.transfer_status == "pending":
        if question.intent == "transfer":
            orders = orders.filter(
                type__in=question.movement_types or ("transfer", "office return"),
                status=OrderRequest.Status.PENDING,
            )
        else:
            orders = orders.filter(status=OrderRequest.Status.PENDING)
            if question.movement_types is not None:
                orders = orders.filter(type__in=question.movement_types)
            if question.type_like:
                orders = orders.filter(type__icontains=question.type_like)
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
            movement_label(str(order.type)),
            cell_quantity(row.quantity or row.new_stock or row.quantity),
            order.transfer_no or order.invoice_no, order.status,
        ]

    if question.transfer_status == "pending":
        title = "Pending transfer requests" if question.intent == "transfer" else "Pending stock entries"
    else:
        title = "Confirmed product conversions"
    return table(
        title,
        ["Date", "Product", "To product", "Warehouse", "To warehouse", "Type", "Quantity", "Reference", "Status"],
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
    # A stock question re-dated by a follow-up becomes an as-of closing balance.
    return replace(question, start=start, end=end), True


def display_quantity(value):
    amount = Decimal(value)
    text = format(amount, ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {'pc' if amount == 1 else 'pcs'}"


def join_names(names):
    """'A', 'A and B', or 'A, B and C' for tied ranking messages."""
    names = list(names)
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f" and {names[-1]}"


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
    pending = question.transfer_status == "pending"
    as_of = as_of_date(question)
    if pending:
        period_text = f" ({period})" if question.start or question.end else ""
    elif as_of:
        period_text = f" as of {as_of}"
    elif question.start or question.end:
        period_text = f" ({period})"
    else:
        period_text = ""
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
        if pending:
            kind = "transfer requests" if question.intent == "transfer" else "stock entries"
            return f"I found no pending {kind}{subject} {where}{period_text}.", []
        return f"I found no {noun}{subject} {where}{period_text}.", []

    if pending:
        kind = "transfer requests" if question.intent == "transfer" else "stock entries"
        return f"Here are the pending {kind}{subject} {where}{period_text}, awaiting confirmation.", []

    if question.latest:
        result = tables[0]
        if result["rows"]:
            row = result["rows"][0]
            columns = result["columns"]
            day = row[columns.index("Date")]
            product = row[columns.index("Product")]
            outlet = row[columns.index("Warehouse")]
            kind_label = row[columns.index("Type")]
            quantity = row[columns.index("Quantity")]
            noun_label = "transfer" if question.intent == "transfer" else "movement"
            when = f" on {day}" if day else ""
            return (
                f"The last {noun_label} was {display_quantity(quantity)} of {product} "
                f"at {outlet}{when} ({movement_label(str(kind_label)).lower()}).",
                [],
            )

    if question.intent == "stock":
        detail = tables[-1]
        detail_columns = detail.get("columns") or []
        if question.low_stock:
            rows = [row for row in detail["rows"] if row[2] is not None]
            if detail["title"] == "Total by product":
                items = [f"{row[0]} — {display_quantity(row[2])}" for row in rows]
                lowest = min(Decimal(str(row[2])) for row in rows)
                leaders = [row[0] for row in rows if Decimal(str(row[2])) == lowest]
                if len(leaders) == 1:
                    lead = f"{leaders[0]} is the lowest on hand at {display_quantity(lowest)}"
                else:
                    joined = (
                        " and ".join(leaders) if len(leaders) == 2
                        else ", ".join(leaders[:-1]) + f" and {leaders[-1]}"
                    )
                    lead = f"{joined} are the lowest on hand at {display_quantity(lowest)} each"
                return f"{lead} {where}; here’s every product from lowest to highest.", [
                    {"heading": "Lowest to highest", "items": items},
                ]
            items = [
                f"{row[0]} · {row[2]} — {display_quantity(row[3])}"
                for row in detail["rows"] if len(row) > 3 and row[3] is not None
            ]
            return "Here are the current balances from lowest to highest — the smallest are listed first.", [
                {"heading": "Lowest to highest", "items": items},
            ]
        breakdown = defaultdict(list)
        if detail_columns[:2] == ["Warehouse", "Quantity"]:
            sections = [{"heading": row[0], "items": [display_quantity(row[1])]} for row in detail["rows"]]
        else:
            if detail["title"] != "Total by product":
                for product, _, outlet, quantity in (row[:4] for row in detail["rows"]):
                    breakdown[outlet].append(f"{product} — {display_quantity(quantity)}")
            else:
                for product, _, quantity in (row[:3] for row in detail["rows"]):
                    breakdown["Totals by product"].append(f"{product} — {display_quantity(quantity)}")
            sections = [{"heading": place, "items": items} for place, items in breakdown.items()]
        if question.ranking:
            rows = detail["rows"]
            row = rows[0]
            if detail_columns[:2] == ["Warehouse", "Quantity"]:
                quantity = row[1]
                if len(rows) == 1:
                    return (
                        f"{row[0]} has the {question.ranking} recorded stock{period_text} "
                        f"at {display_quantity(quantity)}.",
                        sections,
                    )
                return (
                    f"{join_names(r[0] for r in rows)} are tied for the {question.ranking} "
                    f"recorded stock{period_text} at {display_quantity(quantity)}.",
                    sections,
                )
            product, _, warehouse, quantity = row[:4]
            if len(rows) == 1:
                if question.by_warehouse:
                    return (
                        f"{warehouse} has the {question.ranking} recorded stock for {product}"
                        f"{period_text} at {display_quantity(quantity)}.",
                        sections,
                    )
                return (
                    f"The {question.ranking} recorded stock for {product} {where}{period_text} "
                    f"is {display_quantity(quantity)}.",
                    sections,
                )
            # Several warehouses share the same top rank — name all of them.
            scope = "" if question.by_warehouse else f" {where}"
            return (
                f"{join_names(r[2] for r in rows)} are tied for the {question.ranking} "
                f"recorded stock{scope} for {product}{period_text} at {display_quantity(quantity)}.",
                sections,
            )
        if question.availability == "out":
            return f"Here are the products with zero or negative recorded stock{period_text} {where}.", sections
        if question.product_ids and len(tables) > 1 and len(tables[0]["rows"]) == 1:
            product, _, quantity = tables[0]["rows"][0][:3]
            return f"{product} has {display_quantity(quantity)} on hand{period_text} {where}. Here’s the breakdown.", sections
        if len(breakdown) == 1 and detail["title"] != "Total by product" and not (offset or detail["has_more"]):
            place, items = next(iter(breakdown.items()))
            label = "product" if len(items) == 1 else "products"
            return f"Here’s the closing stock{period_text} for {len(items)} {label} in {place}.", sections
        return f"Here are the recorded closing balances{period_text} {where}.", sections

    if question.summary and question.intent in ("movement", "transfer"):
        result = tables[0]
        columns = result["columns"]
        if question.ranking:
            rows = result["rows"]
            if len(rows) == 1:
                label, quantity = rows[0][0], rows[0][-1]
                subject_noun = "transfer" if question.intent == "transfer" else "movement"
                return (
                    f"The {question.ranking} recorded {subject_noun}{subject} {where}{period_text} "
                    f"is {label} at {display_quantity(quantity)}.",
                    [],
                )
            return f"Here are the {question.ranking} movement totals{subject} {where}{period_text}.", [
                {"heading": row[0], "items": [display_quantity(row[-1])]} for row in rows
            ]
        qty_index = columns.index("Quantity")
        average_index = columns.index("Average per day") if "Average per day" in columns else None
        value_index = columns.index("Value (DP)") if "Value (DP)" in columns else None
        sections = defaultdict(list)
        for row in result["rows"]:
            product, kind = row[0], row[2]
            location = f" in {row[3]}" if question.by_warehouse else ""
            quantity = row[average_index] if average_index is not None else row[qty_index]
            suffix = " per active day" if average_index is not None else ""
            cell = (display_quantity(quantity) if quantity is not None else "—") + suffix
            if value_index is not None:
                cell += f" · {row[value_index]} DP / {row[value_index + 1]} TP"
            sections[product].append(f"{movement_label(kind)}{location} — {cell}")
        if question.intent == "transfer":
            head = "transfer totals"
        elif question.averaging:
            head = "movement averages"
        else:
            head = "posted movement totals"
        return f"Here are the {head}{subject} {where}{period_text}.", [
            {"heading": name, "items": items} for name, items in sections.items()
        ]

    if question.intent == "movement":
        rows = tables[0]["rows"]
        columns = tables[0]["columns"]
        user_index = columns.index("User") if question.show_user and "User" in columns else None
        party_index = columns.index("Party") if question.show_party and "Party" in columns else None
        dp_index = columns.index("Value (DP)") if question.show_value and "Value (DP)" in columns else None
        tp_index = columns.index("Value (TP)") if question.show_value and "Value (TP)" in columns else None

        def extras(row):
            text = ""
            if user_index is not None and row[user_index]:
                text += f" by {row[user_index]}"
            if party_index is not None and row[party_index]:
                text += f" · {row[party_index]}"
            if dp_index is not None:
                text += f" · Value {row[dp_index]} DP / {row[tp_index]} TP"
            return text

        if len(rows) == 1 and not (offset or tables[0]["has_more"]):
            day, product, _, outlet, kind, quantity, reference, *_ = rows[0]
            when = f" on {day}" if day else ""
            ref = f" (ref. {reference})" if reference else ""
            label = movement_label(kind)
            tail = f"{ref}{extras(rows[0])}"
            if label == "Stock in":
                return f"{outlet} received {display_quantity(quantity)} of {product}{when}{tail}.", []
            if label == "Stock out":
                return f"{outlet} issued {display_quantity(quantity)} of {product}{when}{tail}.", []
            return f"{outlet} recorded {display_quantity(quantity)} of {product}{when}{tail} as {label.lower()}.", []
        if 1 < len(rows) <= 6 and not (offset or tables[0]["has_more"]):
            sections = defaultdict(list)
            for row in rows:
                day, product, _, outlet, kind, quantity, reference, *_ = row
                date_text = f"{day} · " if day else ""
                ref_text = f" · Ref {reference}" if reference else ""
                sections[outlet].append(
                    f"{date_text}{product} — {display_quantity(quantity)} · {movement_label(kind)}"
                    f"{ref_text}{extras(row)}"
                )
            return f"I found {len(rows)} posted stock movements{subject} {where}{period_text}.", [
                {"heading": name, "items": items} for name, items in sections.items()
            ]
    return f"Here are the {noun}{subject} {where}{period_text}.", []


def query_inventory(question, permitted, products, offset):
    if question.warehouse_ids - permitted.keys():
        raise PermissionDenied("You can query inventory for your assigned warehouse.")
    outlets = question.warehouse_ids or permitted.keys()
    pending = question.transfer_status == "pending"
    if pending:
        tables = [request_answer(question, outlets, offset)]
    elif question.intent == "stock":
        tables = stock_answer(question, outlets, offset)
    elif question.intent == "movement":
        tables = ledger_answer(question, outlets, offset)
    else:
        tables = ledger_answer(question, outlets, offset)
        if question.movement_types is None and not question.latest:
            tables.append(request_answer(question, outlets, offset))
    scope = ", ".join(sorted(permitted[pk] for pk in outlets)) if question.warehouse_ids or len(permitted) == 1 else "All warehouses"
    as_of = as_of_date(question)
    if question.intent == "stock" and not pending:
        period = f"As of {as_of}" if as_of else None
    else:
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
        "period": period,
        "as_of": timezone.now(),
        "tables": tables if has_rows else [],
        "has_more": any(result["has_more"] for result in tables),
        "collapse_records": bool(sections) or (
            not pending and question.intent == "movement" and len(tables[0]["rows"]) == 1
            and not (offset or tables[0]["has_more"])
        ),
        "note": (
            "Totals count each transfer once, at the sending warehouse."
            if has_rows and question.intent == "transfer" and question.summary
            else (
                "A transfer can have an entry at each warehouse."
                if has_rows and question.intent == "transfer" and not pending
                else None
            )
        ),
    }
