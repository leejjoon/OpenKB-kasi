"""PageIndex document module.

A thin adapter that exposes the existing long-PDF / PageIndex pipeline through
the :class:`~openkb.modules.base.DocumentModule` protocol. It deliberately does
**not** rewrite ``openkb.indexer`` — it wraps the tested code so existing
PageIndex knowledge bases ingest, query, and remove identically.
"""
from __future__ import annotations

from pathlib import Path

from openkb.modules.base import DocumentModule, IngestResult, RetrievalToolSpec


class PageIndexModule(DocumentModule):
    """Long PDFs (page count >= threshold), indexed via PageIndex."""

    name = "pageindex"
    doc_type = "pageindex"

    def __init__(self, threshold: int = 20):
        self.threshold = threshold

    def detect(self, src: Path, kb_dir: Path) -> bool:
        if src.suffix.lower() != ".pdf":
            return False
        from openkb.converter import get_pdf_page_count

        return get_pdf_page_count(src) >= self.threshold

    def ingest(self, src: Path, kb_dir: Path) -> IngestResult:
        from openkb.indexer import index_long_document

        result = index_long_document(src, kb_dir)
        return IngestResult(
            doc_name=src.stem,
            description=result.description,
            doc_type="pageindex",
            summary_path=kb_dir / "wiki" / "summaries" / f"{src.stem}.md",
            compile_concepts=True,
            # doc_id lets `openkb remove` free PageIndex's local managed state.
            registry_meta={"doc_id": result.doc_id},
        )

    def retrieve(self, doc_name: str, selector: str, wiki_root: Path) -> str:
        from openkb.agent.tools import get_wiki_page_content

        return get_wiki_page_content(doc_name, selector, str(wiki_root))

    def retrieval_tool_spec(self) -> RetrievalToolSpec | None:
        return RetrievalToolSpec(
            doc_type="pageindex",
            selector_help=(
                "selector is a page spec like '3-5,7'. The summary page's tree "
                "shows section page ranges — use tight ranges, never the whole doc."
            ),
            examples=["3-5,7", "10-12"],
        )
