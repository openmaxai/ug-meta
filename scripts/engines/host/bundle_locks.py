"""Offline validation of a pack's capability locks, shared by the MR and tag checks."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")

PROJECT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)+")
PACKAGE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def uses_of(table: dict) -> object:
    pack = table.get("contracts")
    return pack.get("uses", []) if isinstance(pack, dict) else []


def _normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _locked_names(path: Path) -> set[str]:
    try:
        with path.open("rb") as stream:
            packages = tomllib.load(stream).get("package", [])
    except (OSError, ValueError):
        return set()
    if not isinstance(packages, list):
        return set()
    return {_normalized(p["name"]) for p in packages
            if isinstance(p, dict) and isinstance(p.get("name"), str)}


def check(table: dict, lock: Path) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Return ({uses name: (GitLab project, tag)}, problems). Library entries need no checkout."""
    uses = uses_of(table)
    if uses == []:
        return {}, []
    if not isinstance(uses, list) or not all(isinstance(name, str) and name for name in uses):
        return {}, ["skill-pack.toml [contracts].uses must be a list of names"]
    names = set(uses)
    bundle = table.get("bundle", {})
    if not isinstance(bundle, dict):
        return {}, ["skill-pack.toml [bundle] must be a table"]
    libraries = bundle.get("library", {})
    problems = []
    if not isinstance(libraries, dict):
        problems.append("skill-pack.toml [bundle.library] must map uses names to uv.lock package names")
        libraries = {}
    caps = {name: entry for name, entry in bundle.items() if name != "library"}
    for name in sorted(names - caps.keys() - libraries.keys()):
        problems.append(f"{name}: missing a lock in [bundle] or [bundle.library]")
    for name in sorted(caps.keys() & libraries.keys()):
        problems.append(f"{name}: listed in both [bundle] and [bundle.library]")

    locked = _locked_names(lock) if libraries else set()
    for name, package in sorted(libraries.items()):
        if name not in names:
            problems.append(f"{name}: [bundle.library] entry is not in uses")
        elif not isinstance(package, str) or not PACKAGE.fullmatch(package):
            problems.append(f"{name}: [bundle.library] needs a package name")
        elif _normalized(package) not in locked:
            problems.append(f"{name}: package {package!r} is not locked in uv.lock")

    resolved = {}
    for name, entry in sorted(caps.items()):
        if name not in names:
            problems.append(f"{name}: [bundle] entry is not in uses")
            continue
        if not isinstance(entry, dict):
            problems.append(f"{name}: [bundle] entry must give repo and tag")
            continue
        repo, tag = entry.get("repo"), entry.get("tag")
        if not isinstance(repo, str) or not PROJECT.fullmatch(repo) or repo.endswith(".git"):
            problems.append(f"{name}: [bundle] repo must be a GitLab project path without a host or .git suffix")
        elif not isinstance(tag, str) or not TAG.fullmatch(tag):
            problems.append(f"{name}: [bundle] tag must be vX.Y.Z")
        else:
            resolved[name] = (repo, tag)
    return resolved, problems
