"""Citations match R character by character."""

import pytest
from conftest import DOI, golden, use_registry

from inspercidados import InspercidadosError, cite_dataset


@pytest.mark.parametrize("format", ["text", "bibtex", "ris"])
@pytest.mark.parametrize("case", golden("citations"))
def test_formats(server, case, format):
    server.metadata = case
    assert cite_dataset(DOI, format=format) == golden("citations")[case][format]


def test_identifiers(server, monkeypatch):
    use_registry(monkeypatch, {})
    text = cite_dataset("exemplo")
    assert text == golden("citations")["two_authors"]["text"]
    assert cite_dataset(f"https://doi.org/{DOI}") == text


def test_errors(server):
    with pytest.raises(ValueError, match='"text", "bibtex", "ris"'):
        cite_dataset(DOI, format="apa")
    server.go_offline()
    with pytest.raises(InspercidadosError, match="Insper Dataverse: .*503"):
        cite_dataset(DOI)
