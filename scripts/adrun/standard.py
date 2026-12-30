"""Two things the console shows of the ads that run (R32): whether each is set up the one way we make them, and what each formula of the texts brought. Read in the morning with the other numbers; nothing here stops or changes an ad."""

from datetime import timedelta

from ug_meta_api import insights, listing

from . import ads, money

NAMES, SAME = {"selling_point": "卖点", "function": "好处", "detail": "细节", "occasion": "场景", "problem": "解决麻烦", "reassurance": "打消顾虑", "renewal": "新品",
         "offer": "优惠", "review": "真人评价", "client": "客户原文", None: "没有标公式"}, {"fabric": "selling_point"}  # kept as "fabric" before adcopy 0.5.0
SETUP = {"destination": ("点击去哪里", "只去自己的网站，不进 Meta 店铺，也不开 App"), "button": ("按钮", "去逛逛（Shop now）"), "url_tags": ("网址里的追踪参数", "五项都带：来源、付费、系列、广告、广告组"),
         "changes": ("Meta 自动改创意", "全部关掉，只留裁剪和扩边"), "texts": ("文案", "至少两条正文、两条标题；全是客户原文的不限"), "goal": ("优化目标", "下单")}
KINDS = {"body": ("bodies", "正文"), "title": ("titles", "标题")}


def read(meta, rows, last, cur):
    """What the two tables are made of: the ads that run, and what each text brought in the 28 days that end on `last`. `rows`: those days by ad."""
    running = listing.setups(meta, ads.URL_TAGS, "PURCHASE", ("crop", "expand"))
    texts = {kind: insights.texts(meta, kind, last - timedelta(days=27), last, cur, {a["id"]: a[many][0] for a in running if len(a[many]) == 1}, rows) for kind, (many, _name) in KINDS.items()}
    return {"running": running, "texts": texts, "spend": sum(r["spend"] for r in rows)}


def past(state, running, day):
    """The ads that run with an offer whose last day is over."""
    return [a["name"] for a in running if any(until and until < day.isoformat() for t in (*a["bodies"], *a["titles"]) for _f, until in [state["wrote"].get(t) or (None, None)])]


def off(state, wrong, texts):                       # what is not as SETUP asks: one text is enough when it is the client's own
    return {*wrong} - ({"texts"} if {(state["wrote"].get(t) or [None])[0] for t in texts} == {"client"} else set())


def leads_to(creative):
    """Every address a click on the ad may open, as Meta gives it back: the ad's own, its button's, each card's and those of the asset feed."""
    story, feed = creative.get("object_story_spec") or {}, creative.get("asset_feed_spec") or {}
    parts = [p for k in ("link_data", "video_data", "template_data") if (ad := story.get(k)) for p in (ad, *(ad.get("child_attachments") or ()))]
    return {x.rstrip("/") for x in (*(p.get("link") for p in parts), *(((p.get("call_to_action") or {}).get("value") or {}).get("link") for p in parts),
                                    *(u.get("website_url") for u in feed.get("link_urls") or ())) if x}


def blocks(b):
    """The view of the console, for a board.Board."""
    if not (got := b.data.get("standard")):
        return [{"type": "note", "text": "广告的配置和文案的成绩这次没有读到，明早再读。"}]
    wrong, n = {a["id"]: off(b.state, a["wrong"], (*a["bodies"], *a["titles"])) for a in got["running"]}, len(got["running"])
    bad, fine = {k: [a["name"] for a in got["running"] if k in wrong[a["id"]]] for k in SETUP}, sum(not x for x in wrong.values())
    setup = [{"type": "lead", "text": f"在投的 {n} 条广告里，**{fine} 条**完全按标准配置。程序新建的都按这一套；以前的和手工建的，哪里不一样列在下面。"},
           {"type": "table", "title": "广告配置的标准", "head": ["项目", "标准", "合标准", "不合的，举几条"],
            "rows": [[name, want, f"{n - len(bad[k])} / {n}", "、".join(x[:40] for x in bad[k][:3]) + ("……" if len(bad[k]) > 3 else "") or "没有"] for k, (name, want) in SETUP.items()]}]
    told = [x for kind, (_many, name) in KINDS.items() for x in _formulas(b, got, kind, name)]
    return told + [{"type": "note", "text": "一条广告带几条文案时，钱是 Meta 自己分给各条的，不是公平对比：只当线索，不会自动停用哪个公式。「没有标公式」是以前写的文案。"}] + setup


def groups(b):
    """{(kind, formula): the rows of its texts}, of each kind the most spent first."""
    by = {}
    for kind in KINDS:
        for r in ((b.data.get("standard") or {}).get("texts") or {}).get(kind) or []:
            by.setdefault((kind, SAME.get(f := (b.state["wrote"].get(r["text"]) or [None])[0], f)), []).append(r)
    return dict(sorted(by.items(), key=lambda x: -sum(r["spend"] for r in x[1])))


def _formulas(b, got, kind, name):
    rows, ruled, best = [], b.ruled(b.lands)["text"], None
    for (k, f), texts in groups(b).items():
        if k != kind:
            continue
        a, x = money.total(texts), ruled[k, f]
        best = f if x.get("cheapest") else best
        said = {"good": "已经赚钱", "too_few": "还看不出", "none": "没判"}.get(x["verdict"]) or f"加购比平均{'便宜' if x['verdict'] == 'cheaper' else '贵'} {x['percent']}%"
        rows.append([NAMES.get(f, f), str(len({r["text"] for r in texts})), b.m(a["spend"]), str(a["cart"]), str(a["checkout"]), str(a["orders"]), money.ratio(a["sales"], a["spend"]), said])
    lead = f"{name}：加购最便宜的是**{NAMES.get(best, best)}**。" if best else f"{name}：哪个公式好，这次没判，明早再看。" if b.unjudged else f"{name}：哪个公式好，还看不出：要至少两个公式的加购都够多才比。"
    left = got["spend"] - sum(r["spend"] for r in got["texts"][kind])
    return [{"type": "lead", "text": lead}, *([{"type": "table", "title": f"{name}的公式，近 28 天", "head": ["公式", "几条", "花费", "加购", "结账", "下单", "每花 1 元带回", "看得出什么"], "rows": rows}] if rows else []),
            *([{"type": "note", "text": f"另有 {b.m(left)} 的花费分不到哪一条{name}：Meta 没有拆，或广告已经停了。"}] if left > 0 else [])]
