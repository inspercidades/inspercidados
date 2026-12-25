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
    with pytest.raises(ic.InspercidadosError, match="neither a dataset alias"):
        ic.open_project("zzz")
    with pytest.raises(ic.InspercidadosError, match="No project is registered"):
        ic.open_project("mortalidade_sp_old")
