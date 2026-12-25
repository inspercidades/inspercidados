"""Access to datasets from Insper Cidades."""

from ._registry import InspercidadosError
from .discovery import list_datasets, list_projects, list_resources, open_project

__all__ = [
    "InspercidadosError",
    "list_datasets",
    "list_projects",
    "list_resources",
    "open_project",
]
