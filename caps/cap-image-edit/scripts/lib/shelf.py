"""What `shelf.delivery/1` fixes for a delivery made here: the note's name, the files a shelf takes, a file's size name."""

from __future__ import annotations

import math
import re

CONTRACT = "shelf.delivery/1"
NOTE = "sources.json"
EXTENSIONS = (".jpg", ".jpeg", ".png")
SIZES = {"4x5": 0.8, "9x16": 9 / 16, "1x1": 1.0, "16x9": 16 / 9, "1.91x1": 1.91}
CLEAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")


def size_of(width: int, height: int) -> str:
    """The size a file is named by: a usual ratio it is within 2 percent of, else its own reduced ratio."""
    for name, ratio in SIZES.items():
        if abs(width / height - ratio) / ratio <= 0.02:
            return name
    g = math.gcd(width, height)
    return f"{width // g}x{height // g}"
