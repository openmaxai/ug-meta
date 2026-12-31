"""`export unit.economics/1`: what one unit earns at a price, product by product, from the figures a unit.inputs/1 file gives.
A pure reckoning: nothing is read and nothing is kept. A cost that was not given is never taken for 0, and whether a profit is
enough is the caller's to say.

    unit_cost  = purchase x rate + domestic_freight + freight + import_tax + packaging + stock_used + sample_fee / moq
    to_hand(p) = p x settle_ratio + sum(max(p x ratio - cap, 0) over the capped fees) - fees.per_unit
    profit     = to_hand(p) - unit_cost x cost_share - (last_mile + voucher + return_loss + other) - p x extra_ratio

Ported from product-selection@92efd73:scripts/selection_tool.py (calc_cost) and ecommerce-onboarding@76ba8ad:scripts/profit.py
(UnitEconomics).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

GOODS = ("domestic_freight", "freight", "import_tax", "packaging", "stock_used")
SELLING = ("last_mile", "voucher", "return_loss", "other")
FREIGHTS = ("domestic_freight", "freight", "last_mile")
IN_SETTLE_RATIO = ("voucher", "return_loss")       # a shop's settled orders paid these out already
MISSING = ("price", "fees", "purchase", "domestic_freight", "freight", "import_tax", "packaging", "last_mile", "voucher",
           "return_loss", "stock_used", "other")   # the contract's order
CHECK_TOLERANCE = Decimal("0.001")                 # of the break-even price
ZERO, ONE = Decimal(0), Decimal(1)


def _d(x) -> Decimal:
    return Decimal(str(x))


def _round(x: Decimal, step: str = "0.01") -> float:
    return float(x.quantize(Decimal(step), ROUND_HALF_UP)) + 0.0             # + 0.0: never -0.0


def _to_hand(price: Decimal, settle: Decimal, per_unit: Decimal, caps: list) -> Decimal:
    """What the platform pays out of `price`: a capped fee stops at its cap."""
    return price * settle + sum((max(price * r - c, ZERO) for r, c in caps), ZERO) - per_unit


def _price_for(fixed: Decimal, k: Decimal, caps: list) -> Decimal | None:
    """The price that leaves `fixed` (every cost that does not grow with the price) after the shares; k is what a unit of price
    leaves with no fee at its cap. None when no price does."""
    on: set[int] = set()                                                     # the fees taken at their cap
    for _ in range(len(caps) + 1):
        left = k + sum((caps[i][0] for i in on), ZERO)
        if left <= 0:
            return None
        price = (fixed + sum((caps[i][1] for i in on), ZERO)) / left
        now = {i for i, (r, c) in enumerate(caps) if price * r > c}
        if now == on:
            break
        on = now
    return price


def _row(item: dict, currency: str, stress: dict | None, warn) -> dict:
    fees, buy = item.get("fees"), item.get("purchase")
    shares = fees or {"settle_ratio": 1}                       # no fee shares known: nothing is taken for the platform
    price = None if "price" not in item else _d(item["price"])
    settled = bool(fees) and fees["basis"] == "settled"
    lines: dict[str, Decimal] = {}
    for line in item["lines"]:
        lines[line["kind"]] = lines.get(line["kind"], ZERO) + _d(line["amount"])

    known = set(lines) | ({"purchase"} if buy else set()) | (set(IN_SETTLE_RATIO) if settled else set())
    absent = (set(item["expects"]) - known) | ({"price"} if price is None else set()) | (set() if fees else {"fees"})
    missing = [kind for kind in MISSING if kind in absent]
    row = {"id": item["id"], "status": "incomplete", "missing": missing}
    if buy:
        row["quoted"] = buy["quoted"]
    if fees:
        row["fee_basis"] = fees["basis"]

    def invalid(problem: str) -> dict:
        row.update(status="invalid", problem=problem)
        return row

    if settled and set(IN_SETTLE_RATIO) & set(lines):
        return invalid("counted_twice")
    if buy and buy["currency"] != currency and "rate" not in buy:
        return invalid("rate_missing")

    moq, sample = item.get("moq"), _d(item.get("sample_fee", 0))
    if sample and not moq:
        warn("sample_fee_not_spread", item["id"], "a sample fee is spread over the first order: without moq it is left out")
    settle = _d(shares["settle_ratio"])
    share = _d(shares.get("cost_share", 1))
    per_unit = _d(shares.get("per_unit", 0))
    caps = [(_d(c["ratio"]), _d(c["cap"])) for c in shares.get("caps", [])]
    extra = _d(item.get("extra_ratio", 0))
    min_profit = None if "min_profit" not in item else _d(item["min_profit"])

    def unit_cost(purchase_times=ONE, freight_times=ONE) -> Decimal:
        total = _d(buy["amount"]) * _d(buy.get("rate", 1)) * purchase_times if buy else ZERO
        total += sum(lines.get(k, ZERO) * (freight_times if k in FREIGHTS else ONE) for k in GOODS)
        return total + (sample / moq if moq else ZERO)

    def selling(freight_times=ONE) -> Decimal:
        return sum((lines.get(k, ZERO) * (freight_times if k in FREIGHTS else ONE) for k in SELLING), ZERO)

    def profit(p: Decimal, cost: Decimal, sold: Decimal) -> Decimal:
        return _to_hand(p, settle, per_unit, caps) - cost * share - sold - p * extra

    goods_known = not set(missing) - {"price", "fees"}
    if goods_known:
        row["unit_cost"] = _round(unit_cost())
        if moq:
            row["first_order_cash"] = _round(moq * (unit_cost() - lines.get("stock_used", ZERO)))

    if missing:
        if price is None:
            return row
        # what the price leaves for the costs still unknown, the least profit set aside
        room = profit(price, unit_cost(), selling()) - (min_profit or ZERO)
        row["cost_room"] = _round(room)
        if min_profit is None:
            warn("min_profit_not_taken", item["id"], "no min_profit was given: cost_room takes none off")
        if missing == ["purchase"]:
            row["status"] = "capped"
            if share and room >= 0:
                cap, into = room / share, currency
                if "purchase_currency" in item and "purchase_rate" in item:
                    cap, into = cap / _d(item["purchase_rate"]), item["purchase_currency"]
                row["purchase_cap"] = {"amount": _round(cap), "currency": into}
        return row

    row["platform_keeps"] = _round(price - _to_hand(price, settle, per_unit, caps))
    cost, sold = unit_cost(), selling()
    fixed, k = cost * share + per_unit + sold, settle - extra
    breakeven = _price_for(fixed, k, caps)
    floor = None if min_profit is None else _price_for(fixed + min_profit, k, caps)
    # no price breaks even, or it would be 0 (every cost 0), which calc_cost never took for one; the floor fails with it
    if breakeven is None or breakeven <= 0:
        return invalid("fees_too_high")
    checks = [(breakeven, ZERO)] + ([] if floor is None else [(floor, min_profit)])
    if any(abs(profit(p, cost, sold) - want) > CHECK_TOLERANCE * abs(p) for p, want in checks):
        return invalid("check_failed")

    earned = profit(price, cost, sold)
    row.update(status="computed", profit=_round(earned), margin_ratio=_round(earned / price, "0.0001"),
               breakeven_price=_round(breakeven))
    if floor is not None and floor >= 0:
        row["floor_price"] = _round(floor)
    if stress:
        times = {name: ONE + _d(stress[f"{name}_percent"]) / 100 for name in ("price", "purchase", "freight")}
        row["stress_profit"] = _round(profit(price * times["price"], unit_cost(times["purchase"], times["freight"]),
                                             selling(times["freight"])))
    if min_profit is not None:
        row["ad_room"] = _round(earned - min_profit)
    if "creator" in item:
        # the creator's commission takes the place of the affiliate commission the settled orders already paid
        back = _d(fees.get("affiliate_ratio", 0)) if settled else ZERO
        creator = item["creator"]
        row["creator_profit"] = _round(earned + price * back - price * _d(creator["commission_ratio"])
                                       - _d(creator["sample_per_unit"]))
    return row


def reckon(doc: dict) -> dict:
    """{"request", "currency", "items", "warnings"} from a unit.inputs/1 document that fits its schema: one row per product, in
    its order."""
    warnings: list[dict] = []

    def warn(code: str, item_id: str, message: str) -> None:
        warnings.append({"code": code, "message": f"{item_id}: {message}", "params": {"id": item_id}})

    items = [_row(item, doc["currency"], doc.get("stress"), warn) for item in doc["items"]]
    return {"request": doc["request"], "currency": doc["currency"], "items": items, "warnings": warnings}
