import pytest

from inspercidados import InspercidadosError
from inspercidados._resolve import resolve_dataset, resolve_resource_name

pytestmark = pytest.mark.usefixtures("frozen_registry")


@pytest.mark.parametrize("x", [None, 1, ["a", "b"], ""])
def test_invalid_input(x):
    with pytest.raises((TypeError, ValueError), match="single non-empty string"):
        resolve_dataset(x)


@pytest.mark.parametrize(
    ("x", "message"),
    [
        ("10.7910/DVN/ABCDEF", "not an Insper Dataverse DOI"),
        ("https://doi.org/10.7910/DVN/ABCDEF", "Could not extract"),
        ("nope", "not found"),
        ("mortalidade_sp_old", 'no longer available[\\s\\S]*Use "mortalidade_sp"'),
        ("densidade_vertical_sp", "no longer available[\\s\\S]*list_datasets"),
        ("_unpublished_2", "not published for download[\\s\\S]*secure data room"),
    ],
)
def test_errors_say_what_happened(x, message):
    with pytest.raises(InspercidadosError, match=message):
        resolve_dataset(x)


def entry(**defaults):
    return {"resources": {name: {"default": d} for name, d in defaults.items()}}


def test_resource_name():
    assert resolve_resource_name(entry(a=False), "x") == "a"
    assert resolve_resource_name(entry(a=False, b=True), "x") == "b"
    assert resolve_resource_name(entry(a=False, b=True), "x", "a") == "a"
    with pytest.raises(InspercidadosError, match='several resources[\\s\\S]*"a", "b"'):
        resolve_resource_name(entry(a=False, b=False), "x")
    with pytest.raises(InspercidadosError, match='"c" is not available'):
        resolve_resource_name(entry(a=False, b=True), "x", "c")
    with pytest.raises(TypeError, match="single string"):
        resolve_resource_name(entry(a=True), "x", ["a"])
