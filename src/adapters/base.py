"""
Common interface for source adapters.

Each adapter exposes SOURCE_NAME and extract(), allowing new sources to be
added without changing the rest of the pipeline. This relies on duck typing.
"""

from typing import Protocol


class SourceAdapter(Protocol):
    """Every adapter exposes SOURCE_NAME and extract()."""

    SOURCE_NAME: str

    def extract(self, source_ref: str) -> list:
        ...