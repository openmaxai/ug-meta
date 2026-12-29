"""The strict reader of a skill pack's registry TSVs (ssot/).

  * read_tsv()          strict TSV: the header holds every required column,
                        every row has the header's cell count (a tab inside
                        a cell cannot hide), no stray carriage return, and
                        an id column (or tuple of columns) is non-empty and
                        unique when named. No quoting: a cell is everything
                        between two tabs. Registry file problems are coded
                        (registry_file_missing, registry_file_invalid), so
                        doctor and fail() can say them.

The fact key, decision key and threshold registries (FactKeys,
DecisionRegistry, Thresholds), limits_file() and superseded_overrides() left
the kit in 0.180.0: engines/flow reads `read_tsv` only, and no current
consumer of agent-flow/kit used them.

Test: kit/tests/test_registry.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from kit.contract import SkillPackError
from kit.messages import msg



# ---- the strict TSV reader -------------------------------------------------

def _bad(path: Path | str, problem: str) -> SkillPackError:
    return SkillPackError(msg("registry_file_invalid", f"{path}: {problem}",
                            path=str(path), problem=problem))


def read_tsv(path: Path | str, required: Iterable[str], *,
             id_col: str | tuple[str, ...] | None = None
             ) -> list[dict[str, str]]:
    """The rows of a registry TSV as dicts (cells stripped), strictly: see
    the module docstring. Blank lines are skipped."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SkillPackError(msg("registry_file_missing",
                               f"{path}: no such registry file",
                               path=str(path))) from None
    except (OSError, UnicodeDecodeError) as e:
        raise _bad(path, str(e)) from None
    head: list[str] | None = None
    rows: list[dict[str, str]] = []
    for n, line in enumerate(text.split("\n"), start=1):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        if "\r" in line:
            raise _bad(path, f"line {n}: a carriage return inside a cell")
        cells = line.split("\t")
        if head is None:
            head = [c.strip() for c in cells]
            dup = sorted({c for c in head if head.count(c) > 1})
            missing = [c for c in required if c not in head]
            if dup:
                raise _bad(path, f"header repeats {', '.join(dup)}")
            if missing:
                raise _bad(path, f"header lacks {', '.join(missing)}")
            continue
        if len(cells) != len(head):
            raise _bad(path, f"line {n}: {len(cells)} cells, the header has "
                             f"{len(head)} (a tab inside a cell?)")
        rows.append(dict(zip(head, (c.strip() for c in cells))))
    if head is None:
        raise _bad(path, "empty (no header)")
    if id_col is not None:
        cols = (id_col,) if isinstance(id_col, str) else tuple(id_col)
        absent = [c for c in cols if c not in head]
        if absent:
            raise _bad(path, f"id column {', '.join(absent)} not in header")
        seen: set[tuple[str, ...]] = set()
        for r in rows:
            ident = tuple(r[c] for c in cols)
            if not all(ident):
                raise _bad(path, f"a row has an empty {'/'.join(cols)}")
            if ident in seen:
                raise _bad(path, f"{'/'.join(cols)} {'/'.join(ident)} is "
                                 f"listed twice")
            seen.add(ident)
    return rows

