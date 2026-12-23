"""One campaign per country, one ad set per product, one ad per creative: kept right every hour, reported every day."""


class Refusal(Exception):
    """A request that cannot be met, with its code and the one command that fixes it."""

    def __init__(self, code, text, nxt="openmax-meta doctor --live"):
        super().__init__(text)
        self.code, self.text, self.next = code, text, nxt


class Unclear(Exception):
    """A reading that cannot be trusted: nothing is changed on it, and it is reported."""
