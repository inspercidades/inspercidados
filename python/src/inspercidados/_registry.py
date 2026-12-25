"""Read the dataset registry, from GitHub or from the copy in the package."""

import json
import os
import urllib.request
from http.client import HTTPException
from pathlib import Path

# Newest registry schema this version understands. R/utils.R and
# data-raw/build_registry.R hold the same number.
REGISTRY_SCHEMA_VERSION = 1

_URL = "https://raw.githubusercontent.com/inspercidades/inspercidados/main/inst/"
_DATA = Path(__file__).parent / "data"

# File name -> field that holds its entries.
_FIELDS = {"datasets.json": "datasets", "projects.json": "projects"}

_cache = {}


class InspercidadosError(Exception):
    """A dataset, project, or file could not be found or read."""


def read_registry():
    return _registry_files()["datasets.json"]


def read_projects():
    return _registry_files()["projects.json"]


def as_list(value):
    """The registry stores one-element lists as plain values."""
    if value is None:
        return []
    return [value] if isinstance(value, str | int | float) else list(value)


def quoted(values):
    return ", ".join(f'"{value}"' for value in as_list(values))


def _registry_source():
    source = os.environ.get("INSPERCIDADOS_REGISTRY") or "remote"
    if source not in ("remote", "bundled"):
        raise ValueError(
            'INSPERCIDADOS_REGISTRY must be "remote" or "bundled", '
            f"not {quoted(source)}."
        )
    return source


def _registry_files():
    source = _registry_source()
    if source not in _cache:
        files = _read_all(_fetch) if source == "remote" else None
        files = files or _read_all(_read_bundled)
        if files is None:
            raise InspercidadosError(
                "The package data registry is missing or unreadable. "
                "Try reinstalling the package."
            )
        _cache[source] = files
    return _cache[source]


def _read_all(read):
    """Both files or neither, so projects never point at unknown aliases."""
    out = {}
    for file, field in _FIELDS.items():
        try:
            out[file] = _unwrap(json.loads(read(file)), field)
        # ValueError covers invalid JSON and UTF-8, RecursionError deep nesting.
        except (OSError, HTTPException, ValueError, RecursionError):
            return None
        if out[file] is None:
            return None
    return out


def _fetch(file):
    with urllib.request.urlopen(urllib.request.Request(_URL + file), timeout=3) as res:
        return res.read()


def _read_bundled(file):
    return (_DATA / file).read_bytes()


def _unwrap(content, field):
    """Entries of a registry file, or None when this version cannot read it."""
    if not isinstance(content, dict):
        return None
    version = content.get("schema_version")
    entries = content.get(field)
    known = type(version) in (int, float) and version <= REGISTRY_SCHEMA_VERSION
    if not known or not isinstance(entries, dict):
        return None
    return entries if all(isinstance(x, dict) for x in entries.values()) else None
