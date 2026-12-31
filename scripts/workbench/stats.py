"""Build workbench snapshots from a console Board after it has been built."""

import json
from datetime import timedelta

from adrun import money, report
from adrun.words import tr

from .spend_daily import CLICK, RESCALE, SHOP_ZERO_DECIMALS, THREE_DECIMALS

CONTRACT = "meta.stats/1"
PERIODS = ("d28", "d1", "d7", "month", "m3")
MAX_BYTES = 256 * 1024
TABLES = {"products": "product_id", "creatives": "creative_id", "campaigns": "campaign_id", "ads": "ad_id"}
OFF_REASONS = {"client", "kind", "unclear", "unread", "deleted", "stock"}


def read(board):
    """Return ({period: document}, {period: reason}), using only the morning snapshot."""
    if board is None:
        return {}, dict.fromkeys(PERIODS, tr("没有读到今天的控制台数据"))
    shop_id = board.s.get("shop_id")
    shop = board.data.get("shop") or {}
    shop_currency = shop.get("currency")
    if board.last != board.now.astimezone(board.zone).date() - timedelta(days=1):
        reason = tr("控制台数据截止日不是昨天")
    elif not shop_id:
        reason = tr("投放设置缺店铺编号")
    elif board.cur in THREE_DECIMALS:
        reason = tr("{currency} 需要三位小数，Meta 取数只保留两位", currency=board.cur)
    elif shop_currency in THREE_DECIMALS:
        reason = tr("店铺币种 {currency} 需要三位小数，控制台换算只保留两位", currency=shop_currency)
    else:
        reason = None
    if reason:
        return {}, dict.fromkeys(PERIODS, reason)

    header = {
        "producer": "meta", "produced_at": board.now.isoformat(timespec="seconds"),
        "shop": {"platform": "shopify", "id": shop_id}, "account": {"id": board.s["account"]},
        "currency": board.cur, "shop_currency": shop_currency, "timezone": board.zone.key,
        "attribution": {"source": "meta_reported", "window": CLICK}, "day": board.last.isoformat(),
    }
    documents, skipped = {}, {}
    for period in PERIODS:
        doc = {**header, "period": period}
        if period == "m3" and period not in board.data["ranges"]:
            doc.update(status="unavailable", reason="history_unavailable")
        else:
            doc.update(_snapshot(board, period, shop))
        fitted = _fit(doc)
        if fitted is None:
            skipped[period] = tr("工作台成绩的汇总超过文件大小上限")
        else:
            documents[period] = fitted
    return documents, skipped


def _snapshot(board, period, shop):
    available = board.sold.get(period) is not None
    status = "available" if available else "orders_incomplete" if shop else "orders_missing"
    if not board.target:
        judgment = "minimum_roas_unset"
    else:
        judgment = "service_unavailable" if board.unjudged else "available"
    measured = _Markets(board, period, status, shop.get("currency"))
    markets = {label: measured.market(lands) for label, lands in board.choices()}
    whole = markets.pop("all")
    whole.update(measured.countries())
    return {
        "status": "available",
        "window": _dates((report.first_day(period, board.last), board.last)),
        "tracking_warning_28d": board.blind,
        "judgment_status": judgment,
        "shop_order_window": {"from": shop["from"], "to": shop["to"]} if shop else None,
        "markets": {"all": whole, "by_country": markets},
    }


def _dates(span):
    first, last = span
    return {"from": first.isoformat(), "to": last.isoformat()}


def _summary(amounts, factor):
    return {"spend": amounts["spend"] * factor, "purchases": amounts["orders"], "purchase_value": amounts["sales"] * factor}


def _ad_stats(amounts, factor):
    return {**_summary(amounts, factor), "adds_to_cart": amounts["cart"], "checkouts_started": amounts["checkout"]}


def _sales(status, units=0, net=0):
    if status != "available":
        units, net = None, None
    return {"status": status, "units": units, "net_sales": net}


def _product_state(goods, days):
    on = goods["on"]
    reason = goods["why"]
    low = goods.get("low")
    if on:
        reason = None
    elif low and (reason == "stock" or not reason and not goods["ads"]):
        reason = "low_stock"
    elif reason not in OFF_REASONS:
        reason = "waiting" if goods["ads"] else "files" if goods["files"] else "no_files"
    return {"stock": goods["stock"], "is_advertising": on, "off_reason": reason, "days_left": days,
            **({"min_stock_to_advertise": low} if reason == "low_stock" else {})}


class _Markets:
    def __init__(self, board, period, shop_status, shop_currency):
        self.board, self.period, self.shop_status = board, period, shop_status
        self.ad_factor = 100 if board.cur in RESCALE else 1
        self.shop_factor = 100 if shop_currency in RESCALE else 1
        self.shop_divisor = 100 if shop_currency in SHOP_ZERO_DECIMALS else 1
        self.sold = board.sold.get(period) or {}
        self.rows = board.data["ranges"].get(period, [])
        self.by_country = {}
        for row in self.rows:
            self.by_country.setdefault(row["country"], []).append(row)

    def sales(self, units=0, net=0):
        return _sales(self.shop_status, units, net * self.shop_factor // self.shop_divisor)

    def country_sales(self, country):
        sales = self.sold.get(country) or {}
        return self.sales(sum(units for units, _ in sales.get("goods", {}).values()), sales.get("net", 0))

    def countries(self):
        excluded = sorted(set(self.board.data["account"]) - set(self.board.lands))
        span = (report.first_day(self.period, self.board.last), self.board.last)
        return {
            "countries": {
                country: {**_ad_stats(money.total(self.by_country.get(country, [])), self.ad_factor), "shop_sales": self.country_sales(country)}
                for country in self.board.lands
            },
            "shop_only_countries": {country: self.country_sales(country) for country in sorted(self.sold.keys() - set(self.board.lands))},
            "excluded_countries": _summary(self.board.total(excluded, span), self.ad_factor),
        }

    def products(self, lands):
        products = []
        unassigned = {}
        product_ids = {}
        for product_id, product in self.board.products(self.period, lands).items():
            fields = _ad_stats(money.total(product["lines"]), self.ad_factor)
            if product_id in ("other", "catalog"):
                unassigned[product_id] = fields
                continue
            for line in product["lines"]:
                product_ids[(line["ad"], line["country"])] = product_id
            judged = self.board.judged("product", product_id, lands)
            days = {row["country"]: row["daysLeft"] for row in judged.get("runningOut", [])}
            products.append({
                **fields, "product_id": product_id, "name": product["name"],
                "shop_sales": self.sales(product["qty"], product["net"]), "verdict": judged["verdict"],
                "by_country": {
                    country: _product_state(self.board.state["goods"][country][product_id], days.get(country))
                    for country in product["by"]
                },
            })

        other_sales = [sold for country in lands for pid, sold in self.sold.get(country, {}).get("goods", {}).items()
                       if pid not in self.board.state["goods"].get(country, {})]
        unassigned_sales = {"other": self.sales(sum(units for units, _ in other_sales), sum(net for _, net in other_sales)),
                            "catalog": _sales("not_applicable")}
        for kind, sales in unassigned_sales.items():
            if kind not in unassigned:
                unassigned[kind] = _ad_stats(money.total([]), self.ad_factor)
            unassigned[kind]["shop_sales"] = sales
        return products, unassigned, product_ids

    def market(self, lands):
        board = self.board
        # The console preloads all verdicts. A failed preload clears earlier answers and leaves unjudged set.
        products, unassigned, product_ids = self.products(lands)
        rows = [row for row in self.rows if row["country"] in lands]
        creative_groups = {}
        for row in rows:
            if not row["catalog"]:
                creative_groups.setdefault(row["creative"], set()).add(row["ad"])

        def fields(amounts):
            return _ad_stats(dict(zip(money.SUMS, amounts)), self.ad_factor)

        def product_ref(row):
            pid = product_ids.get((row["ad"], row["country"]))
            return {"product_id": pid} if pid is not None else {}

        creatives = []
        for key, amounts, best in report.top([row for row in rows if not row["catalog"]], "all", lambda row: row["creative"]):
            judged = board.judged("creative", key, lands)
            wanted = judged.get("wanted") or []
            cheaper = {"step": wanted[0]["step"], "percent": wanted[0]["cheaperPercent"]} if wanted else None
            creatives.append({**fields(amounts), **product_ref(best), "creative_id": key or best["ad"], "top_ad_id": best["ad"],
                              "ad_count": len(creative_groups[key]), "verdict": judged["verdict"], "cheaper": cheaper})
        campaigns = [{**fields(amounts), "campaign_id": key, "name": best["campaign"]}
                     for key, amounts, best in report.top(rows, "all", lambda row: row["campaign_id"])]
        ads = [{**fields(amounts), **product_ref(best), "ad_id": key, "name": best["name"], "campaign_id": best["campaign_id"]}
               for key, amounts, best in report.top(rows, "all", lambda row: row["ad"])]
        span, current, before, previous = board.comparison(self.period, lands)
        _step, _unit, cuts, buckets = board.trend(*span, lands)
        total = _summary(current, self.ad_factor)
        ad_total = _summary(money.total(rows), self.ad_factor)
        return {
            "total": total,
            "previous": {**_dates(before), **_summary(previous, self.ad_factor)} if previous is not None else None,
            "trend": [{**_dates(cut), **_summary(bucket, self.ad_factor)} for cut, bucket in zip(cuts, buckets)],
            "unassigned": unassigned,
            **{name: sorted(items, key=lambda row: (-row["spend"], row[TABLES[name]]))
               for name, items in (("products", products), ("creatives", creatives), ("campaigns", campaigns), ("ads", ads))},
            "ad_difference": {name: value - ad_total[name] for name, value in total.items()},
            "profit": {"status": "not_available"},
        }


def _trim(market, cap, shop_status):
    out = dict(market)
    for table in TABLES:
        rows = market[table]
        kept, omitted = rows[:cap], rows[cap:]
        out[table] = {"total_count": len(rows), "omitted_count": len(omitted),
                      "omitted_spend": sum(row["spend"] for row in omitted), "rows": kept}
        if table == "products":
            sales = [row["shop_sales"] for row in omitted]
            out[table]["omitted_shop_sales"] = _sales(shop_status, sum(row["units"] or 0 for row in sales),
                                                      sum(row["net_sales"] or 0 for row in sales))
    return out


def _size(doc):
    # Match the complete UTF-8 document written by workbench.hand_over.
    return len((f"# {CONTRACT}\n" + json.dumps(doc, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))


def _fit(doc):
    markets = doc.get("markets")
    if markets is None:
        return doc if _size(doc) <= MAX_BYTES else None
    whole, countries = markets["all"], markets["by_country"]
    status = whole["unassigned"]["other"]["shop_sales"]["status"]

    def candidate(cap):
        return {**doc, "markets": {"all": _trim(whole, cap, status),
                                  "by_country": {country: _trim(market, cap, status) for country, market in countries.items()}}}

    maximum = max(len(market[table]) for market in [whole, *countries.values()] for table in TABLES)
    full = candidate(maximum)
    if _size(full) <= MAX_BYTES:
        return full
    best = candidate(0)
    if _size(best) > MAX_BYTES:
        return None
    low, high = 1, maximum - 1
    while low <= high:
        cap = (low + high) // 2
        fitted = candidate(cap)
        if _size(fitted) <= MAX_BYTES:
            best = fitted
            low = cap + 1
        else:
            high = cap - 1
    return best
