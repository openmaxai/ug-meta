"""The break-even return on ad spend of one market, from one order's own economics: `markets[].break_even` of customer.value/1,
and the same sum for one unit of each product, `markets[].products` (products.py). No repurchase is in it, so a market with no history has one too, and nothing is borrowed from another market.

    ROAS = V / M,  M = (1 - return rate) x (net price - goods) - shipping - (fee share x V + fixed fee),
    net price = V / (1 + tax) when the tax is in V

The caller gives every input (`--break-even MARKET:NAME=VALUE,...`): none has a default and none is guessed.

Ported from skill-pack-playbook@5ce11ae2:kit/onboard.py (break_even).
"""

from __future__ import annotations

import json
import math
import re

from .errors import Refused

SHARES = ("tax", "cogs_share", "return_rate", "fee_share")      # 0 to below 1
AMOUNTS = ("value", "shipping", "fee_fixed")                    # the shop's currency, 0 or more; `value` above 0
INPUTS = ("value", "tax", "tax_in_value", "cogs_share", "return_rate", "shipping", "fee_share", "fee_fixed")
USAGE = "--break-even CC:" + ",".join(f"{n}=..." for n in INPUTS)


def parse(specs: list[str] | None) -> dict[str, dict]:
    """{market: its eight inputs} from the request."""
    out: dict[str, dict] = {}
    for spec in specs or []:
        market, colon, rest = spec.partition(":")

        def refuse(why: str) -> Refused:
            return Refused("break_even_invalid", f"--break-even {market}: {why}", [USAGE], market=market, problem=why)

        if not colon or not re.fullmatch(r"[A-Z]{2}|all", market):
            raise refuse("it starts with a two-letter market (or `all`) and a colon")
        if market in out:
            raise refuse("the market is given twice")
        given: dict = {}
        for pair in rest.split(","):
            name, eq, text = pair.partition("=")
            if not eq or name not in INPUTS or name in given:
                raise refuse(f"{pair!r} is not one NAME=VALUE of {', '.join(INPUTS)}")
            try:
                given[name] = json.loads(text)
            except ValueError:
                raise refuse(f"{name} = {text!r} is not a number or true/false") from None
        missing = [n for n in INPUTS if n not in given]
        if missing:
            raise refuse(f"missing {', '.join(missing)}")
        if not isinstance(given["tax_in_value"], bool):
            raise refuse("tax_in_value is true or false")
        for name in SHARES + AMOUNTS:
            x = given[name]
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
                raise refuse(f"{name} is a number of 0 or more")
            if name in SHARES and x >= 1:
                raise refuse(f"{name} is a share from 0 to below 1")
        if given["value"] == 0:
            raise refuse("value is above 0")
        out[market] = {n: given[n] for n in INPUTS}
    return out


def c(x: float) -> float:
    return round(x + 0.0, 2) + 0.0                              # never -0.0


def one_order(v: float, inputs: dict, goods: float | None = None) -> tuple[float, float, float, float, float]:
    """(net price, goods, what is kept after returns, fee, left) of one order worth `v`. Without `goods` (an amount) they are the
    market's share of the net price. The one place this sum is written."""
    net = v / (1 + inputs["tax"]) if inputs["tax_in_value"] else v
    goods = inputs["cogs_share"] * net if goods is None else goods
    kept = (1 - inputs["return_rate"]) * (net - goods)
    fee = inputs["fee_share"] * v + inputs["fee_fixed"]
    return net, goods, kept, fee, kept - inputs["shipping"] - fee


def work_out(inputs: dict) -> dict | None:
    """{roas, left, steps, inputs}; None when one order leaves nothing before ads (there is no break-even)."""
    v = inputs["value"]
    net, goods, kept, fee, left = one_order(v, inputs)
    if c(left) <= 0:
        return None
    steps = [["value", c(v)], ["net_of_tax", c(net)], ["goods", c(-goods)], ["price_less_goods", c(net - goods)],
             ["after_returns", c(kept)], ["shipping", c(-inputs["shipping"])], ["fee", c(-fee)], ["left", c(left)]]
    return {"roas": round(v / left, 2), "left": c(left), "steps": steps, "inputs": inputs}
