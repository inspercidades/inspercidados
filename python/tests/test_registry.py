import io
import json
import re
from urllib.error import URLError

import pytest

from inspercidados import InspercidadosError, _registry
from inspercidados._registry import read_projects, read_registry

DATASETS = {"schema_version": 1, "datasets": {"new_alias": {"status": "active"}}}
PROJECTS = {"schema_version": 1, "projects": {"new_project": {"datasets": "new_alias"}}}


@pytest.fixture
def remote(monkeypatch):
    """Serve `files` instead of GitHub and record the requested URLs."""
    files = {
        "datasets.json": json.dumps(DATASETS),
        "projects.json": json.dumps(PROJECTS),
    }
    urls = []

    def urlopen(request, timeout):
        urls.append(request.full_url)
        body = files[request.full_url.rsplit("/", 1)[1]]
        if isinstance(body, Exception):
            raise body
        return io.BytesIO(body.encode())

    monkeypatch.delenv("INSPERCIDADOS_REGISTRY")
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return files, urls


def test_remote_registry_is_the_default_and_fetched_once(remote):
    _, urls = remote
    assert list(read_registry()) == ["new_alias"]
    assert list(read_projects()) == ["new_project"]
    read_registry()
    base = "https://raw.githubusercontent.com/inspercidades/inspercidados/main/inst/"
    assert urls == [base + "datasets.json", base + "projects.json"]


@pytest.mark.parametrize("file", ["datasets.json", "projects.json"])
@pytest.mark.parametrize(
    "body",
    [
        URLError("no network"),
        TimeoutError(),
        "not json",
        "[]",
        json.dumps({"schema_version": 1}),
        json.dumps({"schema_version": 1, "datasets": [], "projects": []}),
        json.dumps({"schema_version": 99, "datasets": {}, "projects": {}}),
        json.dumps({"schema_version": "1", "datasets": {}, "projects": {}}),
        json.dumps({"schema_version": True, "datasets": {}, "projects": {}}),
        '{"schema_version": NaN, "datasets": {}, "projects": {}}',
        '{"schema_version": 1, "datasets": {"a": null}, "projects": {"a": null}}',
        "[" * 100_000,
    ],
    ids=lambda x: str(x)[:60],
)
def test_one_bad_remote_file_makes_both_fall_back(remote, file, body):
    files, _ = remote
    files[file] = body
    assert "pemob_anual" in read_registry()
    assert "pemob" in read_projects()


def test_bundled_option_never_fetches():
    # The autouse fixture sets the option and blocks the network.
    assert "pemob_anual" in read_registry()


def test_unknown_registry_option(monkeypatch):
    monkeypatch.setenv("INSPERCIDADOS_REGISTRY", "github")
    with pytest.raises(ValueError, match='"remote" or "bundled"'):
        read_registry()


def test_missing_bundled_file(monkeypatch, tmp_path):
    monkeypatch.setattr(_registry, "_DATA", tmp_path)
    with pytest.raises(InspercidadosError, match="reinstalling"):
        read_registry()


# Contract with inst/*.json. Merging a registry change publishes it to every
# installed copy, so these run on the real files.


def test_registry_entries_are_readable():
    for alias, entry in read_registry().items():
        assert entry["status"] in {"active", "unpublished", "retired"}, alias
        if entry["status"] != "active":
            continue
        assert re.match(r"10\.(60873|48808)/", entry["doi"]), alias
        assert entry["project"] in read_projects(), alias
        resources = entry["resources"]
        defaults = [r for r in resources.values() if r["default"] is True]
        assert len(resources) == 1 or len(defaults) <= 1, alias
        for resource in resources.values():
            assert resource["title"] and _registry.as_list(resource["formats"])
            pattern = re.compile(resource["file_pattern"])
            re.compile(resource["documentation_pattern"] or "")
            for source in ("release", "backup"):
                if source in resource:
                    copy = resource[source]
                    assert copy["repo"] and copy["tag"], alias
                    files = _registry.as_list(copy["files"])
                    assert any(pattern.search(f) for f in files), alias


def test_projects_point_at_registered_datasets():
    for slug, project in read_projects().items():
        assert project["visibility"] in {"public", "private", None}, slug
        for alias in _registry.as_list(project["datasets"]):
            assert alias in read_registry(), slug
