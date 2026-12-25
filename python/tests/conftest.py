import json
import urllib.request
from pathlib import Path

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
