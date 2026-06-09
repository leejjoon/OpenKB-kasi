"""Registry of built-in document modules.

The registry is the single convergence point for ingest routing (``detect``)
and query-time retrieval routing (``module_for_doc_type``). Built-ins are
returned in **priority order** — the first module whose ``detect`` matches a
file wins, so more specific JSON-shape modules are listed before generic ones.

Extensibility: adding a new document type means implementing the
:class:`~openkb.modules.base.DocumentModule` protocol and appending it to
``get_registry``. (Third-party entry-point discovery is intentionally out of
scope for now.)
"""
from __future__ import annotations

import logging
from pathlib import Path

from openkb.modules.base import DocumentModule

logger = logging.getLogger(__name__)


def get_registry(config: dict) -> list[DocumentModule]:
    """Return the built-in document modules in priority order.

    Imports are local to avoid import cycles (modules import from
    ``openkb.converter`` / ``openkb.indexer`` which may import config etc.).
    """
    from openkb.modules.kasi import KasiRegulationModule
    from openkb.modules.pageindex import PageIndexModule

    threshold = int(config.get("pageindex_threshold", 20))
    # KASI (specific JSON shape) is checked before PageIndex (generic long PDF).
    return [
        KasiRegulationModule(),
        PageIndexModule(threshold=threshold),
    ]


def detect_module(src: Path, kb_dir: Path, config: dict) -> DocumentModule | None:
    """Return the first module that claims *src*, or ``None``.

    Each ``detect`` is guarded so a misbehaving module can't abort ingestion.
    """
    for mod in get_registry(config):
        try:
            if mod.detect(src, kb_dir):
                return mod
        except Exception:
            logger.debug("module %s detect() raised for %s", getattr(mod, "name", "?"), src, exc_info=True)
    return None


def module_for_name(name: str | None, config: dict) -> DocumentModule | None:
    """Look up a module by its ``name`` (as stored on ``ConvertResult.module_name``)."""
    if not name:
        return None
    for mod in get_registry(config):
        if mod.name == name:
            return mod
    return None


def module_for_doc_type(doc_type: str | None, config: dict) -> DocumentModule | None:
    """Look up a module by its ``doc_type`` (frontmatter / index label).

    Treats the legacy registry type ``"long_pdf"`` as ``pageindex`` so existing
    KBs keep working.
    """
    if not doc_type:
        return None
    if doc_type == "long_pdf":
        doc_type = "pageindex"
    for mod in get_registry(config):
        if mod.doc_type == doc_type:
            return mod
    return None
