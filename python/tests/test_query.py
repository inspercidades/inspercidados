"""Lazy queries. DuckDB is real and reads parquet files from a folder."""

import json
import sys

import pandas as pd
import pyarrow.parquet as pq
import pytest
from conftest import COPY, DOI, resource, use_registry

from inspercidados import InspercidadosError, query, query_dataset

duckdb = pytest.importorskip("duckdb")

real_connection = query._connection
YEARS = [f"anual_{year}.parquet" for year in (2019, 2020)]
BACKUP = COPY | {"files": "copia.parquet"}
RESOURCES = {
    "anual": resource("^anual_[0-9]{4}[.]", ["parquet", "csv"], default=True),
    "copia": resource("^copia[.]", "parquet", backup=BACKUP),
    "tabela": resource("^anual_", "parquet", [*YEARS, "anual_2020.csv"]),
    "sumiu": resource("^sumiu[.]", "parquet", "sumiu.parquet"),
    "texto": resource("^texto[.]", "csv"),
}


class Connection:
    """Opens `folder/name` for a URL that ends in `name`."""

    def __init__(self, folder):
        self.folder = folder
        self.urls = []
        self.dataverse_error = None

    def read_parquet(self, urls, **args):
        self.urls += urls
        if self.dataverse_error and "dataverse" in urls[0]:
            raise self.dataverse_error
        names = [url.rpartition("/")[2].partition("?")[0] for url in urls]
        paths = [str(self.folder / name) for name in names]
        return real_connection().read_parquet(paths, **args)


@pytest.fixture(autouse=True)
def connection(server, monkeypatch, tmp_path):
    use_registry(monkeypatch, RESOURCES)
    pd.DataFrame({"x": [1, 2]}).to_parquet(tmp_path / YEARS[0])
    pd.DataFrame({"y": ["b"], "x": [3]}).to_parquet(tmp_path / YEARS[1])
    pd.DataFrame({"x": [7]}).to_parquet(tmp_path / "copia.parquet")
    server.files = [*YEARS, "anual_2020.csv", "copia.parquet", "texto.csv"]
    # On Dataverse the URL holds the number of the file.
    for number, name in enumerate(server.files):
        if name.endswith(".parquet"):
            (tmp_path / str(number)).write_bytes((tmp_path / name).read_bytes())
    out = Connection(tmp_path)
    monkeypatch.setattr(query, "_connection", lambda: out)
    return out


def rows(relation):
    return sorted(relation.select("x").fetchall())


def test_combines_the_years(server, connection):
    out = query_dataset("exemplo")
    assert isinstance(out, duckdb.DuckDBPyRelation)
    assert out.columns == ["x", "y"]
    assert rows(out) == [(1,), (2,), (3,)]
    count = out.query("t", "SELECT count(*) AS n FROM t").df()
    assert count.to_dict("list") == {"n": [3]}
    # gbrecs=true keeps queries out of the download counts.
    assert len(server.urls) == 1
    assert all(url.endswith("?gbrecs=true") for url in connection.urls)


@pytest.mark.parametrize("year", [2020, "2020"])
@pytest.mark.parametrize("name", ["anual", "tabela"])
def test_one_year(name, year):
    assert rows(query_dataset("exemplo", resource=name, year=year)) == [(3,)]


def test_same_name_in_two_folders(server):
    server.listing = [
        {"label": YEARS[0], "directoryLabel": x, "dataFile": {"id": i}}
        for i, x in enumerate("ab")
    ]
    assert rows(query_dataset("exemplo")) == [(1,), (2,), (3,)]


def test_release_files_do_not_need_dataverse(server):
    assert len(rows(query_dataset("exemplo", resource="tabela"))) == 3
    assert server.urls == []


@pytest.mark.parametrize(
    ("args", "error", "message"),
    [
        ({"dataset": DOI}, InspercidadosError, "requires a registered"),
        ({"resource": "nada"}, InspercidadosError, "Available resources"),
        ({"resource": "texto"}, InspercidadosError, r'Use get_dataset\("exemplo"\)'),
        ({"year": [2019, 2020]}, TypeError, "`year`"),
        ({"year": 1999}, InspercidadosError, '"1999".\nFiles present: "anual_2019'),
        ({"resource": "sumiu"}, InspercidadosError, 'open "sumiu.parquet" from rel'),
    ],
)
def test_errors(args, error, message):
    with pytest.raises(error, match=message):
        query_dataset(**{"dataset": "exemplo", **args})


def test_missing_duckdb(monkeypatch):
    monkeypatch.setitem(sys.modules, "duckdb", None)
    with pytest.raises(ImportError, match="pip install duckdb"):
        query_dataset("exemplo")


# Some GeoParquet files on GitHub have no version, and DuckDB rejects them unless
# it reads geometry as bytes.
def test_geometry_comes_back_as_bytes(tmp_path):
    geopandas = pytest.importorskip("geopandas")
    path = tmp_path / "mapa.parquet"
    points = geopandas.points_from_xy([-46.6], [-23.5], crs=4326)
    geopandas.GeoDataFrame({"x": [1]}, geometry=points).to_parquet(path)
    table = pq.read_table(path)
    geo = json.loads(table.schema.metadata[b"geo"])
    del geo["version"]
    pq.write_table(table.replace_schema_metadata({"geo": json.dumps(geo)}), path)
    out = real_connection().read_parquet(str(path)).fetchall()
    assert out == [(1, geopandas.array.to_wkb(points)[0])]


# Backups ---------------------------------------------------------------------


def test_offline_reads_the_backup(server):
    server.go_offline()
    with pytest.warns(UserWarning, match="Using the backup copy") as caught:
        out = query_dataset("exemplo", resource="copia")
    assert rows(out) == [(7,)]
    # The warning points at the call, not at the package.
    assert caught[0].filename == __file__


def test_offline_while_opening_the_file(server, connection):
    server.go_offline("/info/version")
    connection.dataverse_error = duckdb.IOException("no route")
    with pytest.warns(UserWarning, match="Using the backup copy"):
        assert rows(query_dataset("exemplo", resource="copia")) == [(7,)]


def test_withdrawn_files_are_never_served(server, connection):
    server.go_offline("/info/version")
    connection.dataverse_error = duckdb.HTTPException("HTTP 404")
    connection.dataverse_error.status_code = 404
    with pytest.raises(InspercidadosError, match="Insper Dataverse: HTTP 404"):
        query_dataset("exemplo", resource="copia")


def test_failed_releases_are_not_blamed_on_dataverse(server):
    server.go_offline()
    with pytest.raises(InspercidadosError, match='from release "test-tag"'):
        query_dataset("exemplo", resource="sumiu")


def test_malformed_files_are_not_an_outage(server, tmp_path):
    server.go_offline("/info/version")
    number = server.files.index("copia.parquet")
    (tmp_path / str(number)).write_bytes(b"not a parquet file at all")
    with pytest.raises(duckdb.InvalidInputException):
        query_dataset("exemplo", resource="copia")
