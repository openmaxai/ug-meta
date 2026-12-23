"""What an ad hangs in: the body of a new campaign and of a new ad set. Only written here, not sent: the caller posts it and keeps the id.
What to aim for, whom to show it to and how much to spend are the caller's; this holds how Meta wants it said."""

ACTIVE, PAUSED = "ACTIVE", "PAUSED"


def campaign(name, objective, *, categories, category_countries=(), daily=None, cap=None, promoted=None):
    """A campaign, always made PAUSED: a person opens it. Post it to <account>/campaigns.
    `categories`: Meta's special ad categories (housing, credit, jobs, politics…), [] for none; asked for every time, as a wrong one gets ads refused.
    `category_countries`: the countries they are declared for; Meta's documentation wants them as soon as there is a category.
    `daily`, `cap`: the budget of a day and the most it may spend in all, whole minor units of the account's currency. No `daily`: the budgets are
    the ad sets'. `promoted`: the catalog, said now or never: a campaign takes none later."""
    _whole(daily=daily, cap=cap)
    if isinstance(categories, str) or isinstance(category_countries, str):
        raise ValueError("categories and their countries are lists")
    if bool(categories) != bool(category_countries):
        raise ValueError("a special ad category goes with the countries it is declared for")
    body = {"name": name, "objective": objective, "status": PAUSED, "special_ad_categories": list(categories), "buying_type": "AUCTION"}
    if daily is not None:
        body.update(bid_strategy="LOWEST_COST_WITHOUT_CAP", daily_budget=daily)
    else:
        body["is_adset_budget_sharing_enabled"] = False      # Meta wants this said when the budgets are the ad sets'
    if categories:
        body["special_ad_category_country"] = list(category_countries)
    if cap is not None:
        body["spend_cap"] = cap
    if promoted:
        body["promoted_object"] = dict(promoted)
    return body


def ad_set(name, campaign_id, goal, countries, promoted=None, *, destination=None, click_days=None, daily=None, targeting=None, status=PAUSED, extra=None):
    """An ad set. Post it to <account>/adsets.
    `goal`: what Meta optimises for; `promoted`: what that is counted on (the pixel and its event, a page, a product set), None for a goal that
    needs none; `destination`: where a click
    leads (WEBSITE, ON_AD…). `click_days`: results are counted for so many days after a click, and views not at all; None leaves it to Meta.
    `daily`: only when the campaign has no budget. `targeting` is laid over the countries and Meta's own widening of the audience; `extra`,
    other fields of Meta's, over all but the state and the money."""
    _whole(daily=daily)
    if not countries or isinstance(countries, str):
        raise ValueError("an ad set needs the list of its countries")
    if said := {"status", "daily_budget", "lifetime_budget"} & set(extra or {}):
        raise ValueError(f"not in extra: {', '.join(sorted(said))}")
    body = {"name": name, "campaign_id": campaign_id, "status": status, "billing_event": "IMPRESSIONS", "optimization_goal": goal,
            "targeting": {"geo_locations": {"countries": list(countries)}, "targeting_automation": {"advantage_audience": 1}, **(targeting or {})}}
    if promoted:
        body["promoted_object"] = dict(promoted)
    if click_days is not None:
        body["attribution_spec"] = [{"event_type": "CLICK_THROUGH", "window_days": click_days}]
    if destination:
        body["destination_type"] = destination
    if daily is not None:
        body.update(bid_strategy="LOWEST_COST_WITHOUT_CAP", daily_budget=daily)
    return {**body, **(extra or {})}


def _whole(**amounts):
    for what, n in amounts.items():
        if n is not None and (type(n) is not int or n <= 0):
            raise ValueError(f"{what} is whole minor units above zero, not {n!r}")


# What an ad set says of its audience apart from the countries, and what the law of a country wants said.
AUDIENCE = ("age_min", "age_max", "age_range", "genders", "targeting_automation")
SAID = ("optimization_goal", "regional_regulated_categories", "regional_regulation_identities")
ASKED = "targeting,promoted_object," + ",".join(SAID)


def like(ad_set):
    """What new ad sets share with this one (read with the fields ASKED), for the `extra` of ad_set."""
    was, out = ad_set.get("targeting") or {}, {k: ad_set[k] for k in SAID if ad_set.get(k)}
    who = {k: was[k] for k in AUDIENCE if k in was}
    if was.get("excluded_custom_audiences"):
        who["excluded_custom_audiences"] = [{"id": x["id"]} for x in was["excluded_custom_audiences"]]
    return {**out, **({"targeting": who} if who else {})}
