"""Pluggable document modules for OpenKB.

See :mod:`openkb.modules.base` for the ``DocumentModule`` protocol and
:mod:`openkb.modules.registry` for the built-in registry + routing helpers.
"""
from __future__ import annotations

from openkb.modules.base import DocumentModule, IngestResult, RetrievalToolSpec
from openkb.modules.registry import (
    detect_module,
    get_registry,
    module_for_doc_type,
    module_for_name,
)

__all__ = [
    "DocumentModule",
    "IngestResult",
    "RetrievalToolSpec",
    "detect_module",
    "get_registry",
    "module_for_doc_type",
    "module_for_name",
]
