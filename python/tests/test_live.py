"""Read every file on GitHub and compare with R. See fixtures/make_live.R.

Runs only with INSPERCIDADOS_LIVE=true.
"""

import json
import os
import re
import urllib.request

import pytest
from conftest import FIXTURES

from inspercidados._registry import as_list, read_registry
from inspercidados._select import effective_ext
from inspercidados.download import _read_resource
from inspercidados.query import _open_parquet

pytestmark = pytest.mark.skipif(
    os.environ.get("INSPERCIDADOS_LIVE") != "true", reason="needs the network"
)

urlopen = urllib.request.urlopen
FILES = json.loads((FIXTURES / "live.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("expected", FILES, ids=lambda x: x["file"])
def test_same_columns_and_rows_as_r(monkeypatch, expected):
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    name = expected["resource"]
    entry = read_registry()[expected["alias"]]
    definition = entry["resources"][name]
    docs = "docs" in expected
    ext = effective_ext(expected["file"])
    out = _read_resource(
        definition,
        resource=name,
        doi=entry["doi"],
        # Called directly, because get_dataset() reads a backup only while
        # Dataverse is offline.
        release=definition[expected["source"]],
        year=None,
        format=ext,
        docs=docs,
    )
    data = out["data"] if docs else out

    columns = expected["columns"]
    if ext == "gpkg":
        # sf keeps the name stored in the file; geopandas always uses this one.
        columns = [*columns[:-1], "geometry"]
    assert list(data.columns) == columns
    assert len(data) == expected["rows"]
    if docs:
        assert list(out["docs"].columns) == expected["docs"]["columns"]
        assert len(out["docs"]) == expected["docs"]["rows"]


def parquet_resources():
    """Rows that R reads from the parquet files of each resource."""
    rows = {}
    for x in FILES:
        if effective_ext(x["file"]) == "parquet":
            key = (x["alias"], x["resource"], x["source"])
            rows[key] = rows.get(key, 0) + x["rows"]
    return rows.items()


@pytest.mark.parametrize(("key", "rows"), parquet_resources(), ids=str)
def test_queries_find_the_same_rows(key, rows):
    pytest.importorskip("duckdb")
    alias, name, source = key
    entry = read_registry()[alias]
    definition = entry["resources"][name]
    out = _open_parquet(definition, entry["doi"], definition[source], year=None)
    assert out.count("*").fetchall() == [(rows,)]


def test_live_json_covers_the_registry():
    on_github = {
        (alias, name, source, file)
        for alias, entry in read_registry().items()
        for name, definition in (entry.get("resources") or {}).items()
        for source in ("release", "backup")
        if definition.get(source)
        for file in as_list(definition[source]["files"])
        if re.search(definition["file_pattern"], file)
    }
    keys = ("alias", "resource", "source", "file")
    assert {tuple(x[key] for key in keys) for x in FILES} == on_github
