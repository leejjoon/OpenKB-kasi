"""Tests for portion retrieval: module.retrieve + the generic agent tool."""
from __future__ import annotations

import json
from pathlib import Path

from openkb.agent.tools import _read_doc_type, get_document_portion
from openkb.modules.kasi import KasiRegulationModule
from openkb.modules.pageindex import PageIndexModule

FIXTURE = Path(__file__).parent / "fixtures" / "kasi" / "regulation.json"


def _ingested_kb(tmp_path: Path) -> Path:
    (tmp_path / ".openkb").mkdir()
    (tmp_path / ".openkb" / "config.yaml").write_text(
        "model: test\nlanguage: ko\n", encoding="utf-8")
    KasiRegulationModule().ingest(FIXTURE, tmp_path)
    return tmp_path


# --- regulation module.retrieve -------------------------------------------
def test_regulation_retrieve_chapter(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = KasiRegulationModule().retrieve("regulation", "chapter=1", kb / "wiki")
    assert out.startswith("# 제1장")


def test_regulation_retrieve_article(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = KasiRegulationModule().retrieve("regulation", "article=2", kb / "wiki")
    assert "제2조" in out.splitlines()[0]


def test_regulation_retrieve_byeolpyo(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = KasiRegulationModule().retrieve("regulation", "byeolpyo=1", kb / "wiki")
    assert "별표 1" in out


def test_regulation_retrieve_bad_selector_returns_error(tmp_path):
    kb = _ingested_kb(tmp_path)
    # `section` without `chapter` is rejected by the renderer; surfaced as text.
    out = KasiRegulationModule().retrieve("regulation", "section=1", kb / "wiki")
    assert out.startswith("Invalid selector")


def test_regulation_retrieve_unknown_key(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = KasiRegulationModule().retrieve("regulation", "page=3", kb / "wiki")
    assert out.startswith("Invalid selector")


def test_regulation_retrieve_missing_doc(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = KasiRegulationModule().retrieve("nope", "chapter=1", kb / "wiki")
    assert "File not found" in out


# --- generic tool routes by frontmatter doc_type --------------------------
def test_get_document_portion_routes_to_regulation(tmp_path):
    kb = _ingested_kb(tmp_path)
    out = get_document_portion("regulation", "chapter=1", str(kb / "wiki"))
    assert out.startswith("# 제1장")


def test_get_document_portion_missing_summary(tmp_path):
    (tmp_path / ".openkb").mkdir()
    (tmp_path / "wiki").mkdir()
    out = get_document_portion("ghost", "chapter=1", str(tmp_path / "wiki"))
    assert "File not found" in out


def test_read_doc_type(tmp_path):
    kb = _ingested_kb(tmp_path)
    assert _read_doc_type(kb / "wiki" / "summaries" / "regulation.md") == "regulation"


def test_read_doc_type_no_frontmatter_defaults_short(tmp_path):
    page = tmp_path / "p.md"
    page.write_text("no frontmatter here", encoding="utf-8")
    assert _read_doc_type(page) == "short"


# --- pageindex module.retrieve delegates to page-content reader -----------
def test_pageindex_retrieve_delegates_to_page_content(tmp_path):
    wiki = tmp_path / "wiki"
    sources = wiki / "sources"
    sources.mkdir(parents=True)
    (sources / "paper.json").write_text(
        json.dumps([
            {"page": 1, "content": "page one", "images": []},
            {"page": 2, "content": "page two", "images": []},
            {"page": 3, "content": "page three", "images": []},
        ]),
        encoding="utf-8",
    )
    out = PageIndexModule().retrieve("paper", "2-3", wiki)
    assert "page two" in out and "page three" in out
    assert "page one" not in out
