"""Same calls, same results as the R package. See fixtures/make_golden.R."""

import warnings

import pytest
from conftest import golden

import inspercidados as ic
from inspercidados._resolve import resolve_dataset
from inspercidados._select import select_dv_file

pytestmark = pytest.mark.usefixtures("frozen_registry")

COLUMNS = {
    ic.list_datasets: (
        "alias title description theme region project access is_spatial "
        "formats keywords doi"
    ).split(),
    ic.list_resources: "resource title is_spatial years formats default".split(),
    ic.list_projects: ("project title repo_url visibility n_datasets datasets").split(),
}


def rows(df):
    return df.astype(object).where(df.notna(), None).to_dict("records")


def check(fun, call):
    if call.get("error"):
        with pytest.raises((ic.InspercidadosError, TypeError, ValueError)):
            fun(**call["args"])
        return None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        out = fun(**call["args"])
    return out, bool(caught)


@pytest.mark.parametrize("call", golden("list_datasets"), ids=lambda x: str(x["args"]))
def test_list_datasets(call):
    out, _ = check(ic.list_datasets, call)
    assert list(out.columns) == COLUMNS[ic.list_datasets]
    assert rows(out) == call["value"]


@pytest.mark.parametrize("call", golden("list_resources"), ids=lambda x: str(x["args"]))
def test_list_resources(call):
    result = check(ic.list_resources, call)
    if result:
        assert list(result[0].columns) == COLUMNS[ic.list_resources]
        assert rows(result[0]) == call["value"]


@pytest.mark.parametrize("call", golden("list_projects"), ids=lambda x: str(x["args"]))
def test_list_projects(call):
    out, _ = check(ic.list_projects, call)
    assert list(out.columns) == COLUMNS[ic.list_projects]
    assert rows(out) == call["value"]


@pytest.mark.parametrize(
    "call", golden("resolve_dataset"), ids=lambda x: str(x["args"])
)
def test_resolve_dataset(call):
    result = check(resolve_dataset, call)
    if result:
        assert result[0] == call["value"]


@pytest.mark.parametrize("call", golden("select_dv_file"), ids=range(21))
def test_select_dv_file(call):
    result = check(select_dv_file, call)
    if result:
        assert result == (call["value"], call["warning"])
