import io
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd
import pytest

from inspercidados import _registry

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Use the bundled registry, start with an empty cache, block the network."""

    def blocked(*args, **kwargs):
        raise AssertionError("This test tried to use the network.")

    monkeypatch.setenv("INSPERCIDADOS_REGISTRY", "bundled")
    monkeypatch.setattr(_registry, "_cache", {})
    monkeypatch.setattr(urllib.request, "urlopen", blocked)


@pytest.fixture
def frozen_registry(monkeypatch):
    """The small registry that golden.json was made from."""
    monkeypatch.setattr(_registry, "_DATA", FIXTURES / "registry")


def golden(name):
    calls = json.loads((FIXTURES / "golden.json").read_text(encoding="utf-8"))
    return calls[name]


# Small registries and files ---------------------------------------------------

DOI = "10.60873/FK2/TEST"
COPY = {"repo": "inspercidades/data-releases", "tag": "test-tag"}
API = "https://dataverse.datascience.insper.edu.br/api"
LISTING = f"{API}/datasets/:persistentId/versions/:latest/files?persistentId=doi:{DOI}"
METADATA = LISTING.replace("/files", "")
VERSION = f"{API}/info/version"
GITHUB = "https://github.com/inspercidades/data-releases/releases/download/test-tag/"


def resource(pattern, formats, files=None, **fields):
    out = {"title": "", "file_pattern": pattern, "formats": formats, **fields}
    return out | ({"release": COPY | {"files": files}} if files else {})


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
        if url.startswith(GITHUB):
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
    monkeypatch.setattr(urllib.request, "urlopen", out.urlopen)
    return out


def use_registry(monkeypatch, resources, **more):
    entry = {"doi": DOI, "status": "active", "resources": resources}
    files = {"datasets.json": {"exemplo": entry, **more}, "projects.json": {}}
    monkeypatch.setattr(_registry, "_cache", {"bundled": files})
