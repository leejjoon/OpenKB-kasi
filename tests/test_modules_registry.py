"""Tests for the document-module registry and detection routing."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from openkb.modules.kasi import KasiRegulationModule
from openkb.modules.pageindex import PageIndexModule
from openkb.modules.registry import (
    detect_module,
    get_registry,
    module_for_doc_type,
    module_for_name,
)

FIXTURE = Path(__file__).parent / "fixtures" / "kasi" / "regulation.json"


def test_registry_priority_order():
    """KASI (specific JSON shape) is checked before PageIndex (generic PDF)."""
    reg = get_registry({})
    assert isinstance(reg[0], KasiRegulationModule)
    assert isinstance(reg[-1], PageIndexModule)


def test_detect_regulation_json(tmp_path):
    mod = detect_module(FIXTURE, tmp_path, {})
    assert isinstance(mod, KasiRegulationModule)


def test_detect_non_conforming_json_unclaimed(tmp_path):
    junk = tmp_path / "data.json"
    junk.write_text('{"hello": "world"}', encoding="utf-8")
    assert detect_module(junk, tmp_path, {}) is None


def test_detect_malformed_json_unclaimed(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid json", encoding="utf-8")
    assert detect_module(bad, tmp_path, {}) is None


def test_detect_long_pdf(tmp_path):
    pdf = tmp_path / "long.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    with patch("openkb.converter.get_pdf_page_count", return_value=200):
        mod = detect_module(pdf, tmp_path, {"pageindex_threshold": 20})
    assert isinstance(mod, PageIndexModule)


def test_detect_short_pdf_unclaimed(tmp_path):
    pdf = tmp_path / "short.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    with patch("openkb.converter.get_pdf_page_count", return_value=3):
        assert detect_module(pdf, tmp_path, {"pageindex_threshold": 20}) is None


def test_detect_markdown_unclaimed(tmp_path):
    md = tmp_path / "note.md"
    md.write_text("# hi", encoding="utf-8")
    assert detect_module(md, tmp_path, {}) is None


def test_module_for_name():
    assert isinstance(module_for_name("regulation", {}), KasiRegulationModule)
    assert isinstance(module_for_name("pageindex", {}), PageIndexModule)
    assert module_for_name("nope", {}) is None
    assert module_for_name(None, {}) is None


def test_module_for_doc_type():
    assert isinstance(module_for_doc_type("regulation", {}), KasiRegulationModule)
    assert isinstance(module_for_doc_type("pageindex", {}), PageIndexModule)
    # Legacy registry type maps to pageindex.
    assert isinstance(module_for_doc_type("long_pdf", {}), PageIndexModule)
    assert module_for_doc_type("short", {}) is None
    assert module_for_doc_type(None, {}) is None
