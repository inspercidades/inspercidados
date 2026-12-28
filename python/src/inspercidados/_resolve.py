"""Turn an alias, DOI, or URL into a DOI, and pick a resource."""

import re

from ._registry import InspercidadosError, quoted, read_registry


def resolve_dataset(x):
    if not isinstance(x, str):
        raise TypeError("`dataset` must be a single non-empty string.")
    if not x:
        raise ValueError("`dataset` must be a single non-empty string.")

    # Covers DOI URLs, Dataverse landing pages, and bare doi: prefixes.
    if re.match(r"https?://|(?i:doi:)", x):
        found = re.search(r"10\.(?:60873|48808)/[A-Za-z0-9._/-]+", x)
        if not found:
            raise InspercidadosError(
                f"Could not extract an Insper Dataverse DOI from {x}.\n"
                "Expected a 10.60873 or 10.48808 DOI."
            )
        return found[0].rstrip("/")
    if x.startswith("10."):
        if not x.startswith(("10.60873/", "10.48808/")):
            raise InspercidadosError(
                f"{quoted(x)} is not an Insper Dataverse DOI.\n"
                "Supported prefixes: 10.60873, 10.48808."
            )
        return x

    entry = read_registry().get(x)
    if entry is None:
        raise InspercidadosError(
            f"Dataset {quoted(x)} not found.\n"
            "Run list_datasets() to see available datasets.\n"
            'You can also pass a DOI directly, e.g. "10.60873/FK2/TOXCRF".'
        )
    if entry.get("status") == "retired":
        raise InspercidadosError(_retired_message(x, entry))
    if entry.get("status") == "unpublished":
        raise InspercidadosError(
            f"Dataset {quoted(x)} is catalogued but not published for download.\n"
            "Access runs through Insper's secure data room.\n"
            "See https://www.insper.edu.br/cidades for how to request it."
        )
    return entry["doi"]


def _retired_message(alias, entry):
    lines = [f"Dataset {quoted(alias)} is no longer available."]
    if entry.get("reason"):
        lines.append(entry["reason"])
    if entry.get("superseded_by"):
        lines.append(f"Use {quoted(entry['superseded_by'])} instead.")
    else:
        lines.append("Run list_datasets() to see current datasets.")
    return "\n".join(lines)


def registry_entry(x):
    """Full registry entry for an alias, or None for anything else."""
    return read_registry().get(x) if isinstance(x, str) else None


def find_resource(function, dataset, resource):
    """DOI, name, and registry fields of a resource, for the function named."""
    entry = registry_entry(dataset)
    if entry is None:
        raise InspercidadosError(
            f'{function}() requires a registered dataset alias, not "{dataset}".\n'
            "Run list_datasets() to see available aliases.\n"
            "Use get_dataverse() for a DOI or a URL."
        )
    doi = resolve_dataset(dataset)
    name = resolve_resource_name(entry, dataset, resource)
    return doi, name, entry["resources"][name]


def resolve_resource_name(entry, dataset, resource=None):
    resources = entry["resources"]
    if resource is not None:
        if not isinstance(resource, str):
            raise TypeError("`resource` must be a single string or None.")
        if resource not in resources:
            raise InspercidadosError(
                f"Resource {quoted(resource)} is not available for {quoted(dataset)}.\n"
                f"Available resources: {quoted(resources)}"
            )
        return resource
    if len(resources) == 1:
        return next(iter(resources))
    defaults = [name for name, x in resources.items() if x.get("default") is True]
    if len(defaults) != 1:
        raise InspercidadosError(
            f"Dataset {quoted(dataset)} contains several resources.\n"
            f"Choose one with `resource`: {quoted(resources)}.\n"
            f"Run list_resources({quoted(dataset)}) for details."
        )
    return defaults[0]
