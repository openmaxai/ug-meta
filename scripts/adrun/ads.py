"""The names we know our own ads by."""

import hashlib
import re

ACTIVE, PAUSED = "ACTIVE", "PAUSED"
OURS = re.compile(r"\| id-([0-9a-f]{8})(?: ([0-9a-f]{12}))?$")
URL_TAGS = "utm_source=facebook&utm_medium=paid&utm_campaign={{campaign.name}}&utm_content={{ad.name}}&utm_term={{adset.name}}"


def code(country, pid):
    """What stands for one product in one country in a name people see."""
    return hashlib.sha256(f"{country} {pid}".encode()).hexdigest()[:8]


def name(country, label, code_, creative=""):
    return f"{country} {label[:120]} | id-{code_}" + (f" {creative}" if creative else "")


def key(shown):
    """Our key in a shown name: "<code>" or "<code> <creative>"; None for what is not ours, a person's copy too."""
    m = OURS.search(shown or "")
    return " ".join(x for x in m.groups() if x) if m else None
