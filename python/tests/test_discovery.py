import pytest

import inspercidados as ic

pytestmark = pytest.mark.usefixtures("frozen_registry")


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr("webbrowser.open", urls.append)
    return urls


def test_empty_results_warn():
    with pytest.warns(UserWarning, match="No datasets matched"):
        assert ic.list_datasets(search="zzz").empty
    with pytest.warns(UserWarning, match='No projects matched "zzz"'):
        assert ic.list_projects("zzz").empty


def test_empty_results_keep_column_types():
    with pytest.warns(UserWarning):
        out = ic.list_datasets(search="zzz")
    assert str(out["is_spatial"].dtype) == "bool"


def test_registry_values_may_be_null_or_numbers(monkeypatch):
    entry = {
        "status": None,
        "doi": "10.60873/x",
        "resources": {"dados": {"title": "T", "years": [2019, 2020]}},
    }
    monkeypatch.setattr(
        "inspercidados._registry._cache",
        {"bundled": {"datasets.json": {"a": entry}, "projects.json": {}}},
    )
    assert list(ic.list_datasets()["alias"]) == ["a"]
    assert ic.list_resources("a")["years"][0] == "2019, 2020"


def test_invalid_filters():
    with pytest.raises(ValueError, match="include"):
        ic.list_datasets(include="everything")
    with pytest.raises(ValueError, match="search"):
        ic.list_datasets(search="[")


@pytest.mark.parametrize("x", ["pemob", "pemob_anual"])
def test_open_project_takes_a_slug_or_an_alias(x, opened, capsys):
    url = "https://github.com/inspercidades/data-pemob"
    assert ic.open_project(x) == url
    assert opened == [url]
    out = capsys.readouterr().out
    assert "Project: pemob" in out
    assert "pemob_harmonizada" in out
    assert url in out


def test_open_project_can_stay_closed(opened):
    assert ic.open_project("pemob", open=False)
    assert opened == []


def test_open_project_warns_about_private_repositories(opened):
    with pytest.warns(UserWarning, match="private"):
        ic.open_project("motiva")


def test_open_project_without_a_repository(opened, capsys):
    assert ic.open_project("itbi") is None
    assert "not published yet" in capsys.readouterr().out
    assert opened == []


def test_open_project_errors():
    for x in (None, ["pemob"]):
        with pytest.raises(TypeError, match="single string"):
            ic.open_project(x)
    with pytest.raises(ic.InspercidadosError, match="neither a dataset alias"):
        ic.open_project("zzz")
    with pytest.raises(ic.InspercidadosError, match="No project is registered"):
        ic.open_project("mortalidade_sp_old")


@pytest.mark.parametrize("spatial", ["no", "False", 2])
def test_spatial_must_be_true_or_false(spatial):
    with pytest.raises(TypeError, match="`spatial`"):
        ic.list_datasets(spatial=spatial)
