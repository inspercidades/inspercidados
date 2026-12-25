"""Copy the registry from the R package into the Python package."""

import shutil
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class RegistryHook(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        data = root / "src" / "inspercidados" / "data"
        data.mkdir(exist_ok=True)
        for name in ("datasets.json", "projects.json"):
            source = root.parent / "inst" / name
            if source.exists():
                shutil.copy(source, data / name)
            elif not (data / name).exists():
                # An sdist already carries the copy; anything else is an error.
                raise FileNotFoundError(source)
