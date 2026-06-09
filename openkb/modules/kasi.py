"""KASI regulation (원규) document module.

Treats a Korean regulation JSON of a specific shape as the source of truth. The
summary is rendered from a sibling ``{stem}.summary.json`` produced by an
external pipeline (consumed through :mod:`openkb.modules.kasi_render`'s
``--summary`` verb, never by reaching into the sidecar directly). Portion
retrieval maps a ``key=value`` selector onto the renderer's
chapter/section/article/별표 selectors.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

import yaml

from openkb.modules import kasi_render as R
from openkb.modules.base import DocumentModule, IngestResult, RetrievalToolSpec

logger = logging.getLogger(__name__)

# Top-level keys a regulation JSON must carry to be claimed by this module.
_REQUIRED_KEYS = frozenset({"title", "원규분류기호", "조", "조_수", "별표"})

_FRONTMATTER = (
    "---\n"
    "doc_type: regulation\n"
    "full_text: sources/{doc_name}.json\n"
    'retrieval: "chapter=N | chapter=N&section=M | article=N | byeolpyo=N | byeolji=TOKEN"\n'
    "---\n\n"
)


class KasiRegulationModule(DocumentModule):
    """A Korean regulation (원규) JSON document."""

    name = "regulation"
    doc_type = "regulation"

    # ------------------------------------------------------------------ #
    def detect(self, src: Path, kb_dir: Path) -> bool:
        if src.suffix.lower() != ".json":
            return False
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            return False
        return isinstance(data, dict) and _REQUIRED_KEYS.issubset(data.keys())

    # ------------------------------------------------------------------ #
    def ingest(self, src: Path, kb_dir: Path) -> IngestResult:
        """Copy the source JSON (+ summary sidecar) into the KB and write the
        summary page. *src* must be the ORIGINAL file location so its sibling
        ``{stem}.summary.json`` / ``{stem}.meta.yaml`` sidecars are reachable.
        """
        doc_name = src.stem
        wiki = kb_dir / "wiki"
        sources = wiki / "sources"
        summaries = wiki / "summaries"
        sources.mkdir(parents=True, exist_ok=True)
        summaries.mkdir(parents=True, exist_ok=True)

        # 1. Source of truth → sources/{doc_name}.json
        dest_json = sources / f"{doc_name}.json"
        if src.resolve() != dest_json.resolve():
            shutil.copy2(src, dest_json)

        # 2. Summary sidecar → sources/{doc_name}.summary.json (so the summary
        #    page can be re-rendered later without the original file).
        sidecar = R.summary_path(src)
        if sidecar.exists():
            shutil.copy2(sidecar, R.summary_path(dest_json))

        # 3. Summary page (rendered via the module's --summary verb).
        summary_body = R.summary(dest_json)
        summary_md = _FRONTMATTER.format(doc_name=doc_name) + summary_body
        summary_path = summaries / f"{doc_name}.md"
        summary_path.write_text(summary_md, encoding="utf-8")

        # 4. Provenance from the optional meta.yaml sidecar.
        registry_meta = _read_meta_sidecar(src)

        return IngestResult(
            doc_name=doc_name,
            description=_brief(dest_json),
            doc_type="regulation",
            summary_path=summary_path,
            summary_text=summary_body,
            compile_concepts=True,
            registry_meta=registry_meta,
        )

    # ------------------------------------------------------------------ #
    def retrieve(self, doc_name: str, selector: str, wiki_root: Path) -> str:
        root = Path(wiki_root).resolve()
        target = (root / "sources" / f"{doc_name}.json").resolve()
        if not target.is_relative_to(root):
            return "Access denied: path escapes wiki root."
        if not target.exists():
            return f"File not found: sources/{doc_name}.json"
        try:
            return R.retrieve(target, selector)
        except (ValueError, LookupError) as exc:
            return f"Invalid selector {selector!r}: {exc}"

    # ------------------------------------------------------------------ #
    def retrieval_tool_spec(self) -> RetrievalToolSpec | None:
        return RetrievalToolSpec(
            doc_type="regulation",
            selector_help=(
                "selector is a key=value grammar over the regulation's structure: "
                "chapter=N | chapter=N&section=M | article=N | byeolpyo=N | "
                "byeolji=TOKEN. The summary page lists the chapters/sections/"
                "articles to target. Empty selector returns the whole document."
            ),
            examples=["chapter=2", "chapter=2&section=1", "article=15", "byeolpyo=3"],
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _brief(json_path: Path) -> str:
    """A one-line description for index.md, from the doc-level summary or title."""
    summaries = R.load_summaries(json_path)
    if summaries:
        doc_group = (summaries.get("groups") or {}).get("doc") or {}
        text = (doc_group.get("summary") or "").strip()
        if text:
            return text[:200]
    try:
        doc = R.load(json_path)
        return str(doc.get("title", "")).strip()[:200]
    except (OSError, ValueError):
        return ""


def _read_meta_sidecar(src: Path) -> dict:
    """Read ``{stem}.meta.yaml`` next to *src* into registry metadata.

    Tolerant: returns ``{}`` on any error. Handles the ``---`` document
    delimiters the meta files use.
    """
    meta_path = src.with_name(src.stem + ".meta.yaml")
    if not meta_path.exists():
        return {}
    try:
        raw = meta_path.read_text(encoding="utf-8")
        # The meta files wrap their mapping in ``---``/``---`` (frontmatter
        # style), which is two YAML documents; take the first mapping.
        docs = list(yaml.safe_load_all(raw))
    except (OSError, yaml.YAMLError):
        return {}
    data = next((d for d in docs if isinstance(d, dict)), None)
    if not isinstance(data, dict):
        return {}
    out: dict = {}
    for key in ("source_url", "sha256", "ingested"):
        if key in data and data[key] is not None:
            value = data[key]
            # Keep JSON-serializable scalars as-is; stringify the rest (e.g. a
            # YAML date) so it survives the hashes.json round-trip.
            if not isinstance(value, (str, int, float, bool)):
                value = str(value)
            out[key] = value
    return out
