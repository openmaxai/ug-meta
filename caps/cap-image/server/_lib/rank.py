"""How the forms did in the account's own ads, per form made into creatives.

  * only a settled day's score counts: the operator's `fission` (0.5 is the account's median creative), the newest one it wrote;
    blank is no conclusion, never 0;
  * a form's mean is the average of (score - 0.5) over its concluded creatives; its estimate pulls that toward 0 by n/(n+k), so
    three lucky creatives do not outrank thirty steady ones;
  * `won` and `lost` are the operator's own words from creative.learnings/1, counted, never worked out here.

Core (protocol 12.22): reached only through the tool `form_rank` (server/form_rank.py); the rows are read from the pack's database
outside (scripts/lib/rank.py).

From ug/shared/image-creatives-skill-pack@6a40c8b7:scripts/_lib/form_rank.py
"""

from __future__ import annotations

STATES = ("ranked", "collecting", "unknown")


def creative_scores(rows: list[dict]) -> dict[str, float]:
    """{creative: its newest score on a settled day}."""
    best: dict[str, tuple] = {}
    for r in rows:
        if r["settled"] and r["fission"] is not None:
            key = (r["scored_at"] or "", r["date_to"] or "")
            if r["creative_code"] not in best or key >= best[r["creative_code"]][0]:
                best[r["creative_code"]] = (key, r["fission"])
    return {c: v for c, (_, v) in best.items()}


def rank(uses: dict[str, str], rows: list[dict], outcomes: dict[str, str], k: float, min_creatives: int) -> list[dict]:
    """One row per form with a creative: {form, creatives, concluded, estimate, state, won, lost}, best first."""
    scores = creative_scores(rows)
    forms: dict[str, list[str]] = {}
    for creative, form in uses.items():
        forms.setdefault(form, []).append(creative)
    out = []
    for form, creatives in forms.items():
        got = [scores[c] - 0.5 for c in creatives if c in scores]
        n = len(got)
        out.append({"form": form, "creatives": len(creatives), "concluded": n,
                    "estimate": round(sum(got) / (n + k), 4) if n else None,
                    "state": "unknown" if not n else "ranked" if n >= min_creatives else "collecting",
                    "won": sum(outcomes.get(c) == "won" for c in creatives),
                    "lost": sum(outcomes.get(c) == "lost" for c in creatives)})
    out.sort(key=lambda r: (STATES.index(r["state"]), -(r["estimate"] or 0), r["form"]))
    return out


def order(forms: list[dict], ranked: list[dict]) -> list[str]:
    """The recipe's form ids, the forms the account's own ads did best with first; one with no place yet stands at the account's
    median (0). `forms` is [{id, images}] of the recipe."""
    estimate = {r["form"]: r["estimate"] for r in ranked if r["state"] == "ranked"}
    return [f["id"] for f in sorted(forms, key=lambda f: (-estimate.get(f["id"], 0.0), -f["images"], f["id"]))]
