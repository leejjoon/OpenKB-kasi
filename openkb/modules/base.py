"""Pluggable document-module protocol for OpenKB.

A *document module* generalizes the previously-hardcoded PageIndex / long-PDF
path. A module:

  * **claims** a source file when its format matches (``detect``),
  * **ingests** it — writing a source-of-truth into ``wiki/sources/`` and a
    summary page into ``wiki/summaries/`` (``ingest``),
  * **retrieves** a portion of the document on demand at query time
    (``retrieve``), advertising its selector grammar to the agent
    (``retrieval_tool_spec``).

Conceptually a module is *a tool that answers ``summary`` and
``retrieve(selector)`` over a JSON source of truth*. PageIndex is one such
module (selector = page spec); the kasi-regulation module is another
(selector = ``chapter=N`` / ``article=N`` / ``byeolpyo=N`` …).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass
class IngestResult:
    """What a module returns from :meth:`DocumentModule.ingest`.

    Generalizes ``indexer.IndexResult``. The module has already written the
    source-of-truth + summary page to disk; this carries what the caller needs
    to run the optional concept/entity compile pass and to record registry
    bookkeeping.
    """

    doc_name: str
    description: str = ""              # → index.md doc brief
    doc_type: str = "short"           # frontmatter / index.md label, e.g. "regulation"
    summary_path: Path | None = None  # the summary page the module wrote
    summary_text: str = ""            # rendered summary body (for tests / inspection)
    compile_concepts: bool = True     # run the LLM concept/entity post-pass?
    registry_meta: dict = field(default_factory=dict)  # extra keys merged into the hash registry


@dataclass
class RetrievalToolSpec:
    """How a module advertises portion-retrieval to the query agent.

    The agent registers a single generic ``get_document_portion(doc_name,
    selector)`` tool; this spec supplies the per-``doc_type`` help text injected
    into the agent's instructions so it knows the selector grammar.
    """

    doc_type: str
    selector_help: str
    examples: list[str] = field(default_factory=list)


@runtime_checkable
class DocumentModule(Protocol):
    """A pluggable document type. Stateless; one instance per process.

    Attributes:
        name: stable identifier used by :data:`converter.ConvertResult.module_name`
            and registry lookup (also the ``hashes.json`` ``type`` for new modules).
        doc_type: the frontmatter / ``index.md`` label, used to route retrieval.
    """

    name: str
    doc_type: str

    def detect(self, src: Path, kb_dir: Path) -> bool:
        """Return True if this module claims *src*. Cheap & side-effect-free.

        The first module (in registry priority order) whose ``detect`` returns
        True wins.
        """
        ...

    def ingest(self, src: Path, kb_dir: Path) -> IngestResult:
        """Write ``wiki/sources/{doc_name}.*`` (source of truth) and
        ``wiki/summaries/{doc_name}.md`` (summary page with frontmatter), then
        return an :class:`IngestResult`. Must NOT run concept/entity
        compilation — the caller runs that generically when
        ``IngestResult.compile_concepts`` is True.
        """
        ...

    def retrieve(self, doc_name: str, selector: str, wiki_root: Path) -> str:
        """Extract a portion of the document.

        *selector* is a single module-defined string (a page spec, or a
        ``key=value[&key=value]`` selector grammar). Returns formatted text for
        the LLM, or an error message string (never raises on bad input).
        """
        ...

    def retrieval_tool_spec(self) -> RetrievalToolSpec | None:
        """Describe the retrieval selector grammar for the query agent, or
        ``None`` if this module exposes no portion retrieval."""
        ...
