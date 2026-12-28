"""Downloads from Insper Dataverse and the switch to backup copies."""

import json
import re
import urllib.error
import urllib.request

import pytest
from conftest import (
    API,
    COPY,
    DOI,
    FIXTURES,
    GITHUB,
    LISTING,
    VERSION,
    Response,
    golden,
    resource,
    use_registry,
)

from inspercidados import InspercidadosError, get_dataset, get_dataverse

# One resource with a backup that lacks the tab format, and one without a backup.
BACKUP = COPY | {"files": "dados.csv"}
RESOURCES = {
    "dados": resource("^dados[.]", ["rds", "csv", "tab"], default=True, backup=BACKUP),
    "extra": resource("^extra[.]", "csv"),
    "dicionario": resource("^dados[.]", "csv", documentation_pattern="^dict[.]"),
}


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    use_registry(monkeypatch, RESOURCES)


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
    # The contents below are not the recorded ones.
    for file in server.listing:
        del file["dataFile"]["originalFileSize"]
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


# Without the name of the upload, its format is unknown. The converted file is
# always separated by tabs, and it is larger than listed because of its header.
def test_converted_files_without_the_uploaded_name(server):
    file = {"id": 1, "originalFileFormat": "text/csv", "filesize": 4}
    server.listing = [{"label": "dados.tab", "dataFile": file}]
    out = get_dataverse(DOI)
    assert server.urls[-1] == file_url(1)
    assert out.to_dict("list") == {"x": [2], "y": ["b"]}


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
    assert server.urls[-1] == GITHUB + "dados.csv"
    assert out.to_dict("list") == {"x": [1], "y": ["a"]}
    assert out.attrs == {"doi": DOI, "release": "inspercidades/data-releases@test-tag"}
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
@pytest.mark.parametrize("status", [401, 404])
def test_withdrawn_deposits_are_never_served(server, path, status):
    server.broken = {path: status, VERSION: 503}
    with pytest.raises(InspercidadosError, match=f"{status}.*\n.*withdrawn"):
        get_dataset("exemplo", format="csv")
    assert not any("github.com" in url for url in server.urls)


# Dataverse answers 403 to every request from some networks, such as GitHub's.
def test_blocked_networks_read_the_backup(server):
    server.broken = {"dataverse.datascience": 403}
    with pytest.warns(UserWarning, match="Using the backup copy"):
        get_dataset("exemplo")


@pytest.mark.parametrize(
    ("args", "error"),
    [({"year": [2020]}, TypeError), ({"format": "xlsx"}, InspercidadosError)],
)
def test_wrong_arguments_are_not_reported_as_an_outage(server, args, error):
    server.go_offline()
    with pytest.raises(error, match="`year`|Available formats"):
        get_dataset("exemplo", resource="extra", **args)
    assert server.urls == []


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


@pytest.mark.parametrize("files", [True, False])
def test_part_of_a_year_fails_before_any_request(server, files):
    with pytest.raises(ValueError, match="four digits"):
        get_dataverse(DOI, year=20, files=files)
    assert server.urls == []


def test_same_name_in_two_folders(server):
    server.files = ["x.csv", "x.csv", "y.csv"]
    server.listing = [
        {"label": "x.csv", "directoryLabel": "a", "dataFile": {"id": 0}},
        {"label": "x.csv", "directoryLabel": "b", "dataFile": {"id": 1}},
        {"label": "y.csv", "directoryLabel": "b", "dataFile": {"id": 2}},
    ]
    assert get_dataverse(DOI, files=True) == ["a/x.csv", "b/x.csv", "y.csv"]
    get_dataverse(DOI, filename="b/x.csv")
    assert server.urls[-1] == file_url(1)
    # Documentation stays documentation when its name comes with a folder.
    for file in server.listing[:2]:
        file["label"] = "Documentacao.csv"
    get_dataverse(DOI)
    assert server.urls[-1] == file_url(2)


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


# The size comes from the listing, because the answer may not give one.
@pytest.mark.parametrize("converted", [False, True])
def test_downloads_shorter_than_listed_fail(server, monkeypatch, converted):
    file = {"id": 0, "filesize": 5 if converted else 900}
    if converted:
        file |= {"originalFileName": "dados.csv", "originalFileSize": 900}
    server.listing = [{"label": "dados.csv", "dataFile": file}]
    server.uploads = {file_url(0, original=True): "dados.csv"}

    def urlopen(request, timeout):
        out = server.urlopen(request, timeout)
        out.headers = {}
        return out

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(InspercidadosError, match="8 of 900 bytes"):
        get_dataverse(DOI)


def test_incomplete_downloads_fail(server, monkeypatch):
    def urlopen(request, timeout):
        if "/access/" in request.full_url:
            return Response(b"x,y\n1,a\n", length=1000)
        return server.urlopen(request, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(InspercidadosError, match="8 of 1000 bytes"):
        get_dataverse(DOI, filename="dados.csv")
