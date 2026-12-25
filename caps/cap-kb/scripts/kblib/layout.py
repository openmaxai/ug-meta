"""The one layout under a client's root folder and the plain names in it (kb.writes/1's rules for paths and names)."""

from __future__ import annotations

import re

TOPS = ("inbox", "products", "brand", "campaigns", "competitors", "data", "archive")
ARCHIVE = "archive"
SHARED = "_shared"
SOURCES_FILE = "sources.json"
NAME_MAX = 200
# The knowledge base holds 8 levels: a root may be at level 3, and products/<product>/ads/<creative>/<file> takes 5 below it.
PATH_MAX_PARTS = 5
ROOT_MAX_LEVEL = 3
_PART = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_FILE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*(\.[a-z0-9]+)+")
MEDIA = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif", ".tif", ".tiff", ".bmp", ".mp4", ".mov", ".m4v", ".webm",
         ".avi", ".mkv", ".mpg", ".mpeg")
# What an upload is called until its bytes are checked, and what it is called when the check fails.
UPLOADING = ".uploading-"
FAILED = ".check-failed"


def path_problem(path: str) -> str | None:
    """Why `path` (relative to the root, "/" between) is not a folder of the layout; None when it is."""
    parts = path.split("/")
    if parts[0] not in TOPS:
        return f"the first folder is one of {', '.join(TOPS)}"
    if len(parts) > PATH_MAX_PARTS - 1:
        return f"at most {PATH_MAX_PARTS - 1} folders below the root"
    for n, part in enumerate(parts):
        shared = part == SHARED and n == 1 and parts[0] == "products"
        if not (shared or _PART.fullmatch(part)) or len(part) > NAME_MAX:
            return f"the folder name {part!r} is not lower-case letters, digits and hyphens"
    return None


def name_problem(name: str) -> str | None:
    if len(name) > NAME_MAX:
        return f"a name has at most {NAME_MAX} characters"
    if not _FILE.fullmatch(name):
        return f"{name!r} is not lower-case letters, digits and hyphens with an extension"
    return None


def temporary(name: str) -> bool:
    """A file of an upload that is not (or did not become) a file of the client's."""
    return UPLOADING in name or name.endswith(FAILED)


def creative_folder(path: str) -> bool:
    parts = path.split("/")
    return len(parts) == 4 and parts[0] == "products" and parts[2] == "ads"
