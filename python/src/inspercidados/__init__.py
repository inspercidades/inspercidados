"""Access to datasets from Insper Cidades."""

from ._registry import InspercidadosError
from .cite import cite_dataset
from .discovery import list_datasets, list_projects, list_resources, open_project
from .download import get_dataset, get_dataverse
from .query import query_dataset

__all__ = [
    "InspercidadosError",
    "cite_dataset",
    "get_dataset",
    "get_dataverse",
    "list_datasets",
    "list_projects",
    "list_resources",
    "open_project",
    "query_dataset",
]
