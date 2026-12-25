import gzip
import io
import logging
import sys
import urllib.error
import urllib.request

import pandas as pd
import pytest

from inspercidados import InspercidadosError, _registry, get_dataset
from inspercidados._readers import read_docs, reader_for
from inspercidados.download import _read_resource

DOI = "10.60873/FK2/TEST"
COPY = {"repo": "inspercidades/data-releases", "tag": "test-tag"}
URL = "https://github.com/inspercidades/data-releases/releases/download/test-tag/"
TABLES = [f"tabela_{y}.{x}" for y in (2019, 2020) for x in ("csv", "parquet", "xlsx")]


def resource(pattern, formats, files=None, **fields):
    out = {"title": "", "file_pattern": pattern, "formats": formats, **fields}
    return out | ({"release": COPY | {"files": files}} if files else {})


RESOURCES = {
    "distritos": resource("^distritos[.]", "csv", default=True),
    "tabela": resource(
        "^tabela_[0-9]{4}[.]",
        ["csv", "parquet", "xlsx"],
        [*TABLES, "Documentacao.xlsx"],
    ),
    "sem_dicionario": resource("^tabela_2019[.]", ["csv", "parquet"], TABLES),
    # One file is stored as a plain string in the registry.
    "um_arquivo": resource("^só um[.]", "csv", "só um.csv"),
    "mapa": resource(
        "^mapa[.]",
        ["geojson", "gpkg", "parquet"],
        ["mapa.geojson", "mapa.gpkg", "mapa.parquet"],
        is_spatial=True,
    ),
    "desigual": resource(
        "^t_", ["csv", "xlsx"], ["t_2019.csv", "t_2020.xlsx", "Documentacao.xlsx"]
    ),
    "dicionario": resource(
        "^tabela_2019[.]csv$",
        "csv",
        ["Documentacao.xlsx", "dict_tabela.xlsx", "tabela_2019.csv"],
        documentation_pattern="^dict_tabela[.]xlsx$",
    ),
    "sumiu": resource("^sumiu[.]", "csv", ["outro.csv"]),
    "antigo": resource("^antigo[.]", ["csv", "xls"], ["antigo.xls"]),
}
REGISTRY = {
    "exemplo": {"doi": DOI, "status": "active", "resources": RESOURCES},
    "velho": {"doi": DOI, "status": "retired", "superseded_by": "exemplo"},
}


def content(name):
    """Bytes of a small file, by extension."""
    out = io.BytesIO()
    table = pd.DataFrame({"x": [1], "y": ["a"]})
    if name.endswith(".csv"):
        out.write(b"x,y\n1,a\n")
    elif name.endswith(".parquet"):
        table.to_parquet(out)
    elif name.endswith(".gpkg"):
        geopandas = pytest.importorskip("geopandas")
        point = geopandas.points_from_xy([-46.6], [-23.5], crs=4326)
        geopandas.GeoDataFrame(table, geometry=point).to_file(out, driver="GPKG")
    elif name.endswith(".xlsx"):
        with pd.ExcelWriter(out) as book:
            pd.DataFrame({"nota": [0]}).to_excel(book, sheet_name="Notas", index=False)
            for sheet in ("Dic. tabela_2019", "Dic. time_series"):
                pd.DataFrame({"termo": [sheet]}).to_excel(
                    book, sheet_name=sheet, index=False
                )
    return out.getvalue()


class Response(io.BytesIO):
    def __init__(self, body, length=None):
        super().__init__(body)
        self.headers = {"Content-Length": str(length or len(body))}


@pytest.fixture
def github(monkeypatch):
    """Serve small files in place of GitHub and record the requested URLs."""
    urls = []

    def urlopen(request, timeout=None):
        assert timeout
        urls.append(request.full_url)
        return Response(content(request.full_url))

    registry = {"datasets.json": REGISTRY, "projects.json": {}}
    monkeypatch.setattr(_registry, "_cache", {"bundled": registry})
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return urls


def without(monkeypatch, package):
    monkeypatch.setitem(sys.modules, package, None)


# get_dataset() ---------------------------------------------------------------


def test_explicit_format(github):
    out = get_dataset("exemplo", resource="tabela", year=2020, format="CSV")
    assert github == [URL + "tabela_2020.csv"]
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    assert out.attrs == {"doi": DOI, "release": "inspercidades/data-releases@test-tag"}


def test_default_format_and_log(github, caplog):
    caplog.set_level(logging.INFO, logger="inspercidados")
    out = get_dataset("exemplo", resource="tabela", year="2019")
    assert github == [URL + "tabela_2019.parquet"]
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    assert "test-tag" in caplog.text


def test_spatial_resources_prefer_geopackage(github):
    geopandas = pytest.importorskip("geopandas")
    out = get_dataset("exemplo", resource="mapa")
    assert github == [URL + "mapa.gpkg"]
    assert isinstance(out, geopandas.GeoDataFrame)
    assert out.attrs["doi"] == DOI


def test_one_file_with_special_characters(github):
    get_dataset("exemplo", resource="um_arquivo")
    assert github == [URL + "s%C3%B3%20um.csv"]


@pytest.mark.parametrize(
    ("args", "error", "message"),
    [
        ({"dataset": DOI}, InspercidadosError, "requires a registered"),
        ({"dataset": None}, InspercidadosError, "requires a registered"),
        ({"dataset": "velho"}, InspercidadosError, 'Use "exemplo" instead'),
        ({"resource": "nada"}, InspercidadosError, "Available resources"),
        ({"year": 2018}, InspercidadosError, '"2018"'),
        ({"year": [2019]}, TypeError, "`year`"),
        ({"format": "csv"}, InspercidadosError, "Multiple files remain"),
        ({"format": "gpkg"}, InspercidadosError, '"csv", "parquet", "xlsx"'),
        ({"format": ["csv"]}, TypeError, "`format`"),
        # 2020 exists, but only as Excel.
        (
            {"resource": "desigual", "year": 2020, "format": "csv"},
            InspercidadosError,
            '"2020"',
        ),
        ({"resource": "sumiu"}, InspercidadosError, "may have been restructured"),
        # The file exists only as .xls, although the resource lists csv.
        ({"resource": "antigo", "format": "csv"}, InspercidadosError, "not available"),
        ({"resource": "antigo"}, InspercidadosError, "Unsupported file type"),
    ],
)
def test_errors_come_before_downloads(github, args, error, message):
    with pytest.raises(error, match=message):
        get_dataset(**{"dataset": "exemplo", "resource": "tabela", **args})
    assert github == []


def test_a_copy_may_lack_formats(github):
    files = {"release": COPY | {"files": "tabela_2019.csv"}}
    args = {"resource": "tabela", "doi": DOI, "year": None, "docs": False, **files}
    definition = RESOURCES["tabela"]
    assert len(_read_resource(definition, format=None, **args)) == 1
    with pytest.raises(InspercidadosError, match='Available formats: "csv"$'):
        _read_resource(definition, format="parquet", **args)


# Failed downloads ------------------------------------------------------------


def http_error(*args, **kwargs):
    raise urllib.error.HTTPError("url", 404, "Not Found", None, None)


def no_connection(*args, **kwargs):
    raise urllib.error.URLError("no route to host")


def cut_short(*args, **kwargs):
    return Response(b"x,y\n1,a\n", length=1000)


@pytest.mark.parametrize("urlopen", [http_error, no_connection, cut_short])
def test_failed_downloads_name_the_file_and_the_tag(github, monkeypatch, urlopen):
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(InspercidadosError, match='"só um.csv" from .*"test-tag"'):
        get_dataset("exemplo", resource="um_arquivo")


def test_failed_downloads_say_why(github, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", no_connection)
    with pytest.raises(InspercidadosError, match="no route to host"):
        get_dataset("exemplo", resource="um_arquivo")


# Documentation ---------------------------------------------------------------


def test_docs(github):
    pytest.importorskip("openpyxl")
    out = get_dataset("exemplo", resource="tabela", year=2019, format="csv", docs=True)
    assert list(out) == ["data", "docs"]
    assert github == [URL + "tabela_2019.csv", URL + "Documentacao.xlsx"]
    assert out["docs"].to_dict("list") == {"termo": ["Dic. tabela_2019"]}
    assert out["data"].attrs["release"] == "inspercidades/data-releases@test-tag"


def test_docs_pattern(github):
    pytest.importorskip("openpyxl")
    get_dataset("exemplo", resource="dicionario", docs=True)
    assert github == [URL + "tabela_2019.csv", URL + "dict_tabela.xlsx"]


@pytest.mark.parametrize(
    ("target", "column"),
    [
        ("serie_temporal__time_series.parquet", "termo"),
        ("time_series.csv.gz", "termo"),
        ("iptu.parquet", "nota"),
    ],
)
def test_docs_sheet(tmp_path, target, column):
    pytest.importorskip("openpyxl")
    path = tmp_path / "doc.xlsx"
    path.write_bytes(content("doc.xlsx"))
    assert list(read_docs(path, target)) == [column]


def test_docs_without_a_workbook(github):
    with pytest.warns(UserWarning, match='"test-tag" has no documentation') as caught:
        out = get_dataset("exemplo", resource="sem_dicionario", docs=True)
    assert out["docs"] is None
    assert len(out["data"]) == 1
    # The warning points at the call, not at the package.
    assert caught[0].filename == __file__


# Optional packages -----------------------------------------------------------


@pytest.mark.parametrize("args", [{"format": "xlsx"}, {"format": "csv", "docs": True}])
def test_missing_openpyxl_stops_before_downloads(github, monkeypatch, args):
    without(monkeypatch, "openpyxl")
    with pytest.raises(ImportError, match="pip install openpyxl"):
        get_dataset("exemplo", resource="tabela", year=2019, **args)
    assert github == []


def test_missing_geopandas(github, monkeypatch):
    without(monkeypatch, "geopandas")
    with pytest.warns(UserWarning, match="Install geopandas"):
        get_dataset("exemplo", resource="mapa")
    assert github == [URL + "mapa.parquet"]
    with pytest.raises(ImportError, match="pip install geopandas"):
        get_dataset("exemplo", resource="mapa", format="gpkg")


# Readers ---------------------------------------------------------------------


@pytest.mark.parametrize("name", ["a.csv", "a.tab", "a.tsv", "a.csv.gz", "a.tab.gz"])
def test_text(tmp_path, name):
    sep = "," if "csv" in name else "\t"
    text = f"região{sep}valor\nNone{sep}1.5\nNA{sep}\n".encode()
    path = tmp_path / name
    path.write_bytes(gzip.compress(text) if name.endswith("gz") else text)
    out = reader_for(name)(path)
    assert list(out) == ["região", "valor"]
    # Only empty cells and NA are missing, as in readr.
    assert out["região"][0] == "None"
    assert out.isna().to_numpy().tolist() == [[False, False], [True, True]]


def test_trailing_delimiters_do_not_shift_columns(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("a,b\n1,2,\n3,4,\n")
    assert reader_for("a.csv")(path).to_dict("list") == {"a": [1, 3], "b": [2, 4]}


def test_excel_keeps_cell_types(tmp_path):
    pytest.importorskip("openpyxl")
    path = tmp_path / "a.xlsx"
    days = pd.to_datetime(["2020-01-01", "2020-01-02", None])
    table = pd.DataFrame({"x": ["NA", "None", None], "código": ["01", "2", "3"]})
    table.assign(n=[1, 2, 3], v=[1.5, None, 2], dia=days).to_excel(path, index=False)
    out = reader_for("a.xlsx")(path)
    # Only empty cells are missing, as in readxl.
    assert out["x"][:2].tolist() == ["NA", "None"]
    assert pd.isna(out["x"][2])
    assert out["código"].tolist() == ["01", "2", "3"]
    assert out["n"].dtype == "int64"
    assert out["v"].dtype == "float64"
    assert out["dia"].dtype.kind == "M"


@pytest.mark.parametrize("name", ["a.gpkg", "a.geojson"])
def test_spatial(tmp_path, name):
    geopandas = pytest.importorskip("geopandas")
    points = geopandas.points_from_xy([-46.6], [-23.5], crs=4326)
    path = tmp_path / name
    geopandas.GeoDataFrame({"área": ["Sé"]}, geometry=points).to_file(path)
    out = reader_for(name)(path)
    assert isinstance(out, geopandas.GeoDataFrame)
    assert list(out) == ["área", "geometry"]
    assert out.crs == 4326


@pytest.mark.parametrize("name", ["a.xls", "a.txt.gz", "README"])
def test_unsupported_types(name):
    with pytest.raises(InspercidadosError, match=f'Unsupported .*"{name}"'):
        reader_for(name)


def test_rds():
    with pytest.raises(InspercidadosError, match='cannot read .rds files: "a.rds"'):
        reader_for("a.rds")
