"""Requests shared by the GitHub and Dataverse downloads."""

import shutil
import urllib.request
from http.client import HTTPException
from importlib.metadata import version
from urllib.error import HTTPError

# What urllib raises for a failed request. HTTPError and URLError are OSErrors.
REQUEST_ERRORS = (OSError, HTTPException)


def open_url(url, timeout=60):
    # The timeout covers each wait for data, not the whole download.
    agent = f"inspercidados-python/{version('inspercidados')}"
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except HTTPError as error:
        # Only the status matters. The open answer would hold the connection.
        error.close()
        raise


def download(url, path, size=None):
    """Save `url` to `path`. `size` is the expected number of bytes, if known."""
    with open_url(url) as response, path.open("wb") as file:
        shutil.copyfileobj(response, file)
        expected = size or response.headers.get("Content-Length")
    # Python does not complain when the connection closes early.
    if expected is not None and path.stat().st_size != int(expected):
        raise OSError(f"got {path.stat().st_size} of {expected} bytes")
