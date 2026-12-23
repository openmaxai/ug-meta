"""Two things the console shows of the ads that run (R32): whether each is set up the one way we make them, and what each formula of the texts
brought. Read in the morning with the other numbers; nothing here stops or changes an ad."""

from datetime import timedelta

from ug_meta_api import insights, listing

from . import ads, money

NAMES, SAME = {"selling_point": "卖点", "function": "好处", "detail": "细节", "occasion": "场景", "problem": "解决麻烦", "reassurance": "打消顾虑", "renewal": "新品",
         "offer": "优惠", "review": "真人评价", None: "没有标公式"}, {"fabric": "selling_point"}  # kept as "fabric" before adcopy 0.5.0
SETUP = {"destination": ("点击去哪里", "只去自己的网站，不进 Meta 店铺"), "button": ("按钮", "去逛逛（Shop now）"), "url_tags": ("网址里的追踪参数", "五项都带：来源、付费、系列、广告、广告组"),
         "changes": ("Meta 自动改创意", "全部关掉，只留裁剪和扩边"), "texts": ("文案", "至少两条正文、两条标题"), "goal": ("优化目标", "下单")}
KINDS = {"body": ("bodies", "正文"), "title": ("titles", "标题")}
ENOUGH = 5                          # carts from which what one cost is told


def read(meta, rows, last, cur):
    """What the two tables are made of: the ads that run, and what each text brought in the 28 days that end on `last`. `rows`: those days by ad."""
    running = listing.setups(meta, ads.URL_TAGS, "PURCHASE", ("crop", "expand"))
    texts = {kind: insights.texts(meta, kind, last - timedelta(days=27), last, cur, {a["id"]: a[many][0] for a in running if len(a[many]) == 1}, rows) for kind, (many, _name) in KINDS.items()}
    return {"running": running, "texts": texts, "spend": sum(r["spend"] for r in rows)}


def past(state, running, day):
    """The ads that run with an offer whose last day is over."""
    over = {text for text, (_f, until) in state["wrote"].items() if until and until < day.isoformat()}
    return [a["name"] for a in running if over & {*a["bodies"], *a["titles"]}]


def blocks(b):
    """The view of the console, for a board.Board."""
    if not (got := b.data.get("standard")):
        return [{"type": "note", "text": "广告的配置和文案的成绩这次没有读到，明早再读。"}]
    ads_, n = got["running"], len(got["running"])
    off = {k: [a["name"] for a in ads_ if k in a["wrong"]] for k in SETUP}
    fine = sum(not a["wrong"] for a in ads_)
    setup = [{"type": "lead", "text": f"在投的 {n} 条广告里，**{fine} 条**完全按标准配置。程序新建的都按这一套；以前的和手工建的，哪里不一样列在下面。"},
           {"type": "table", "title": "广告配置的标准", "head": ["项目", "标准", "合标准", "不合的，举几条"],
            "rows": [[name, want, f"{n - len(off[k])} / {n}", "、".join(x[:40] for x in off[k][:3]) + ("……" if len(off[k]) > 3 else "") or "没有"] for k, (name, want) in SETUP.items()]}]
    told = [x for kind, (_many, name) in KINDS.items() for x in _formulas(b, got, kind, name)]
    return told + [{"type": "note", "text": "一条广告带几条文案时，钱是 Meta 自己分给各条的，不是公平对比：只当线索，不会自动停用哪个公式。「没有标公式」是以前写的文案。"}] + setup


def _formulas(b, got, kind, name):
    by = {}
    for r in got["texts"][kind]:
        by.setdefault(SAME.get(f := (b.state["wrote"].get(r["text"]) or [None])[0], f), []).append(r)
    sums = sorted(((f, money.total(rows), len({r["text"] for r in rows})) for f, rows in by.items()), key=lambda x: -x[1]["spend"])
    whole, said, rows = money.total(got["texts"][kind]), {}, []
    for f, a, many in sums:
        told = b.judge([a[k] for k in ("spend", "orders", "sales")], b.lands)
        cut = 1 - a["spend"] * whole["cart"] / (a["cart"] * whole["spend"]) if a["cart"] >= ENOUGH else None
        said[f] = "已经赚钱" if told == "good" else "还看不出" if cut is None else f"加购比平均{'便宜' if cut >= 0 else '贵'} {abs(round(100 * cut))}%"
        rows.append([NAMES.get(f, f), str(many), b.m(a["spend"]), str(a["cart"]), str(a["checkout"]), str(a["orders"]), money.ratio(a["sales"], a["spend"]), said[f]])
    known = {f: a["spend"] / a["cart"] for f, a, _many in sums if f and a["cart"] >= ENOUGH}
    best = min(known, key=known.get) if len(known) > 1 else None
    lead = f"{name}：加购最便宜的是**{NAMES.get(best, best)}**。" if best else f"{name}：哪个公式好，还看不出：要至少两个公式各有 {ENOUGH} 次加购才比。"
    left = got["spend"] - whole["spend"]
    return [{"type": "lead", "text": lead}, *([{"type": "table", "title": f"{name}的公式，近 28 天", "head": ["公式", "几条", "花费", "加购", "结账", "下单", "每花 1 元带回", "看得出什么"], "rows": rows}] if rows else []),
            *([{"type": "note", "text": f"另有 {b.m(left)} 的花费分不到哪一条{name}：Meta 没有拆，或广告已经停了。"}] if left > 0 else [])]
