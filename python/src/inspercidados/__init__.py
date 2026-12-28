"""Access to datasets from Insper Cidades."""

from ._registry import InspercidadosError
from .discovery import list_datasets, list_projects, list_resources, open_project
from .download import get_dataset, get_dataverse

__all__ = [
    "InspercidadosError",
    "get_dataset",
    "get_dataverse",
    "list_datasets",
    "list_projects",
    "list_resources",
    "open_project",
]
