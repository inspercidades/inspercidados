"""Downloads from Insper Dataverse and the switch to backup copies."""

import json
import re
import urllib.error
import urllib.request

import pytest
from conftest import FIXTURES, golden
from test_download import Response, content, resource

from inspercidados import InspercidadosError, _registry, get_dataset, get_dataverse

DOI = "10.60873/FK2/TEST"
API = "https://dataverse.datascience.insper.edu.br/api"
LISTING = f"{API}/datasets/:persistentId/versions/:latest/files?persistentId=doi:{DOI}"
METADATA = LISTING.replace("/files", "")
VERSION = f"{API}/info/version"
BACKUP = "https://github.com/inspercidades/data-releases/releases/download/copia/"

# One resource with a backup that lacks the tab format, and one without a backup.
COPY = {"repo": "inspercidades/data-releases", "tag": "copia", "files": "dados.csv"}
RESOURCES = {
    "dados": resource("^dados[.]", ["rds", "csv", "tab"], default=True, backup=COPY),
    "extra": resource("^extra[.]", "csv"),
    "dicionario": resource("^dados[.]", "csv", documentation_pattern="^dict[.]"),
}
REGISTRY = {"exemplo": {"doi": DOI, "status": "active", "resources": RESOURCES}}


class Server:
    """Stands in for Dataverse and GitHub. Paths in `broken` fail."""

    def __init__(self):
        self.urls = []
        self.broken = {}
        self.files = ["dados.csv", "dados.tab", "dados.rds", "extra.csv"]
        self.listing = None
        self.metadata = "two_authors"
        self.uploads = {}

    def go_offline(self, *parts):
        for part in parts or ("dataverse.datascience",):
            self.broken[part] = 503

    def urlopen(self, request, timeout=None):
        assert timeout
        url = request.full_url
        self.urls.append(url)
        for part, failure in self.broken.items():
            if part in url:
                if isinstance(failure, int):
                    raise urllib.error.HTTPError(url, failure, "Falhou", None, None)
                if isinstance(failure, bytes):
                    return Response(failure)
                raise failure
        return Response(self.body(url))

    def body(self, url):
        if url.startswith(BACKUP):
            return content(url)
        if url == VERSION:
            return b"{}"
        if url == LISTING:
            files = self.listing or [
                {"label": name, "dataFile": {"id": i}}
                for i, name in enumerate(self.files)
            ]
            return json.dumps({"status": "OK", "data": files}).encode()
        if url == METADATA:
            path = FIXTURES / "dataverse" / "metadata.json"
            data = json.loads(path.read_text(encoding="utf-8"))[self.metadata]
            return json.dumps({"status": "OK", "data": data}).encode()
        file = re.fullmatch(API + r"/access/datafile/(\d+)(\?format=original)?", url)
        name = self.uploads.get(url) or self.files[int(file[1])]
        return b"x\ty\n2\tb\n" if name.endswith(".tab") else content(name)


@pytest.fixture
def server(monkeypatch):
    out = Server()
    registry = {"datasets.json": REGISTRY, "projects.json": {}}
    monkeypatch.setattr(_registry, "_cache", {"bundled": registry})
    monkeypatch.setattr(urllib.request, "urlopen", out.urlopen)
    return out


def file_url(number, original=False):
    return f"{API}/access/datafile/{number}" + ("?format=original" if original else "")


# get_dataset() ---------------------------------------------------------------


def test_downloads_from_dataverse(server):
    out = get_dataset("exemplo", format="csv")
    assert server.urls == [LISTING, file_url(0)]
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    # Only copies from GitHub carry a release.
    assert out.attrs == {"doi": DOI}


def test_requests_name_the_package(server, monkeypatch):
    agents = []

    def urlopen(request, timeout):
        agents.append(request.get_header("User-agent"))
        return server.urlopen(request, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    get_dataset("exemplo")
    assert all(re.match(r"inspercidados-python/\d", x) for x in agents)


def test_rds_names_the_other_formats(server):
    with pytest.raises(InspercidadosError, match=r'\.rds files.\n.*: "csv", "tab"$'):
        get_dataset("exemplo", format="RDS")
    assert server.urls == []


# Dataverse turns uploaded tables into .tab files and keeps the upload.
def test_converted_files_are_read_as_uploaded(server):
    server.listing = json.loads(
        (FIXTURES / "dataverse" / "files.json").read_text(encoding="utf-8")
    )["data"]
    excel, text, csv = (file["dataFile"]["id"] for file in server.listing)
    server.uploads = {
        file_url(excel, original=True): "a.xlsx",
        file_url(text, original=True): "a.tab",
        file_url(csv, original=True): "a.csv",
    }
    out = get_dataverse(DOI, filename="skincare_cleanser_reviews.tab")
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    out = get_dataverse(DOI, filename="2026-06-24.tab")
    assert out.to_dict("list") == {"x": [2], "y": ["b"]}
    pytest.importorskip("openpyxl")
    out = get_dataverse(DOI, filename="DATA for Science-Final.tab")
    assert list(out) == ["nota"]


def test_registered_tables_are_read_as_uploaded(server):
    file = {"id": 7, "originalFileName": "dados.csv", "originalFileFormat": "text/csv"}
    server.listing = [{"label": "dados.tab", "dataFile": file}]
    server.uploads = {file_url(7, original=True): "dados.csv"}
    out = get_dataset("exemplo", format="tab")
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}


def test_docs_workbook(server):
    pytest.importorskip("openpyxl")
    server.files = ["Documentacao.xlsx", "dados.csv", "dict.xlsx"]
    out = get_dataset("exemplo", resource="dicionario", docs=True)
    assert server.urls == [LISTING, file_url(1), file_url(2)]
    assert out["docs"].to_dict("list") == {"nota": [0]}
    assert out["data"].attrs == {"doi": DOI}


@pytest.mark.parametrize("case", golden("documentation"))
def test_docs_metadata_matches_r(server, case):
    server.metadata = case
    out = get_dataset("exemplo", format="csv", docs=True)
    assert len(out["data"]) == 1
    expected = golden("documentation")[case]
    assert out["docs"] == {**expected, "doi": DOI, "url": f"https://doi.org/{DOI}"}


# Backups ---------------------------------------------------------------------


@pytest.mark.parametrize("broken", [None, "/access/datafile/"])
def test_offline_reads_the_backup(server, broken):
    server.go_offline(*([broken, VERSION] if broken else []))
    with pytest.warns(UserWarning, match="Using the backup copy") as caught:
        out = get_dataset("exemplo", format="csv")
    assert server.urls[-1] == BACKUP + "dados.csv"
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    assert out.attrs == {"doi": DOI, "release": "inspercidades/data-releases@copia"}
    # The warning points at the call, not at the package.
    assert caught[0].filename == __file__


@pytest.mark.parametrize(
    "failure",
    [urllib.error.URLError("no route"), TimeoutError(), b"<html>Em obras</html>"],
)
def test_every_kind_of_outage_reads_the_backup(server, failure):
    server.broken = {LISTING: failure, VERSION: 503}
    with pytest.warns(UserWarning, match="Using the backup copy"):
        get_dataset("exemplo")


def test_no_backup_while_dataverse_answers(server):
    server.go_offline("/access/datafile/")
    with pytest.raises(InspercidadosError, match='"dados.csv" from Insper.*503'):
        get_dataset("exemplo", format="csv")
    assert server.urls[-1] == VERSION


# A withdrawn deposit answers 404. Serving its backup would undo the withdrawal,
# even if the server stops answering right after.
@pytest.mark.parametrize("path", [LISTING, "/access/datafile/"])
def test_withdrawn_deposits_are_never_served(server, path):
    server.broken = {path: 404, VERSION: 503}
    with pytest.raises(InspercidadosError, match="404.*\n.*withdrawn"):
        get_dataset("exemplo", format="csv")
    assert not any("github.com" in url for url in server.urls)


def test_offline_without_a_backup(server):
    server.go_offline()
    with pytest.raises(InspercidadosError, match="not responding.\n.*no backup copy"):
        get_dataset("exemplo", resource="extra")


def test_offline_names_the_formats_of_the_backup(server):
    server.go_offline()
    with (
        pytest.warns(UserWarning, match="backup"),
        pytest.raises(InspercidadosError, match='Available formats: "csv"$'),
    ):
        get_dataset("exemplo", format="tab")


def test_unreadable_files_are_not_replaced_by_a_backup(server):
    server.broken = {"/access/datafile/": b"", VERSION: 503}
    with pytest.raises(ValueError, match="No columns"):
        get_dataset("exemplo", format="csv")
    assert not any("github.com" in url for url in server.urls)


# get_dataverse() -------------------------------------------------------------


@pytest.mark.parametrize("x", [DOI, f"https://doi.org/{DOI}", "exemplo"])
def test_lists_files(server, x):
    assert get_dataverse(x, files=True) == server.files
    assert server.urls == [LISTING]


def test_picks_a_file(server):
    out = get_dataverse(DOI, file_pattern="^dados")
    assert server.urls == [LISTING, file_url(1)]
    assert out.to_dict("list") == {"x": [2], "y": ["b"]}
    assert out.attrs == {"doi": DOI}
    get_dataverse(DOI, filename="extra.csv")
    assert server.urls[-1] == file_url(3)


def test_ambiguous_files_warn_at_the_call(server):
    server.files = ["a_2019.csv", "a_2020.csv"]
    with pytest.warns(UserWarning, match='using "a_2019.csv"') as caught:
        get_dataverse(DOI)
    assert caught[0].filename == __file__
    get_dataverse(DOI, year=2020)
    assert server.urls[-1] == file_url(1)


def test_spatial_deposits_prefer_geopackage(server):
    geopandas = pytest.importorskip("geopandas")
    server.files = ["mapa.parquet", "mapa.gpkg"]
    assert isinstance(get_dataverse(DOI), geopandas.GeoDataFrame)


def test_rds_names_the_other_files(server):
    with pytest.raises(InspercidadosError, match='"dados.rds".\n.*"dados.csv"'):
        get_dataverse(DOI, filename="dados.rds")
    server.files = ["dados.rds"]
    with pytest.raises(InspercidadosError, match="Other files .*: none"):
        get_dataverse(DOI)


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (403, "403.*\n.*restricted"),
        (404, "404.*\n.*withdrawn"),
        (503, "503: Falhou$"),
        (b"[]", f'Could not read "{DOI}" from Insper Dataverse'),
    ],
)
def test_failed_listings_say_why(server, failure, message):
    server.broken = {LISTING: failure}
    with pytest.raises(InspercidadosError, match=message):
        get_dataverse(DOI)


def test_incomplete_downloads_fail(server, monkeypatch):
    def urlopen(request, timeout):
        if "/access/" in request.full_url:
            return Response(b"x,y\n1,a\n", length=1000)
        return server.urlopen(request, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(InspercidadosError, match="8 of 1000 bytes"):
        get_dataverse(DOI, filename="dados.csv")
