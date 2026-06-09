"""Tests for the KASI regulation document module (detect + ingest)."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from click.testing import CliRunner

from openkb.cli import cli
from openkb.modules.kasi import KasiRegulationModule, _read_meta_sidecar

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "kasi"
FIXTURE = FIXTURE_DIR / "regulation.json"


def _kb(tmp_path: Path) -> Path:
    (tmp_path / ".openkb").mkdir()
    return tmp_path


def test_detect_true(tmp_path):
    assert KasiRegulationModule().detect(FIXTURE, _kb(tmp_path)) is True


def test_detect_false_wrong_suffix(tmp_path):
    other = tmp_path / "x.md"
    other.write_text("# hi", encoding="utf-8")
    assert KasiRegulationModule().detect(other, _kb(tmp_path)) is False


def test_detect_false_malformed(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    assert KasiRegulationModule().detect(bad, _kb(tmp_path)) is False


def test_ingest_writes_sources_and_summary(tmp_path):
    kb = _kb(tmp_path)
    res = KasiRegulationModule().ingest(FIXTURE, kb)

    assert res.doc_type == "regulation"
    assert res.compile_concepts is True
    assert res.doc_name == "regulation"

    # Source of truth + summary sidecar copied into the KB.
    assert (kb / "wiki" / "sources" / "regulation.json").exists()
    assert (kb / "wiki" / "sources" / "regulation.summary.json").exists()

    # Summary page written with the regulation frontmatter.
    summary_page = kb / "wiki" / "summaries" / "regulation.md"
    assert summary_page.exists()
    text = summary_page.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "doc_type: regulation" in text
    assert "full_text: sources/regulation.json" in text
    # Rendered from the provided summary sidecar (not an LLM call).
    assert "테스트용 규정 요약" in text


def test_ingest_description_from_doc_summary(tmp_path):
    res = KasiRegulationModule().ingest(FIXTURE, _kb(tmp_path))
    assert "테스트용 규정 요약" in res.description


def test_ingest_registry_meta_from_meta_yaml(tmp_path):
    res = KasiRegulationModule().ingest(FIXTURE, _kb(tmp_path))
    assert res.registry_meta.get("sha256")
    # JSON-serializable scalars only (the YAML date is stringified).
    assert isinstance(res.registry_meta.get("ingested"), str)


def test_read_meta_sidecar_missing(tmp_path):
    lone = tmp_path / "lone.json"
    lone.write_text("{}", encoding="utf-8")
    assert _read_meta_sidecar(lone) == {}


# --- CLI integration: `openkb add <regulation.json>` ----------------------
# Exercises the real convert_document → module detection → ingest → registry
# path; only the LLM concept/entity compile pass is mocked.
def test_cli_add_regulation_end_to_end(kb_dir):
    runner = CliRunner()
    with patch("openkb.agent.compiler.compile_from_summary", new_callable=AsyncMock) as cfs, \
         patch("openkb.cli._setup_llm_key"):
        result = runner.invoke(
            cli, ["--kb-dir", str(kb_dir), "add", str(FIXTURE)],
        )

    assert result.exit_code == 0, result.output
    # The regulation module was used to compile (not the short-doc path).
    cfs.assert_awaited_once()
    assert cfs.call_args.kwargs.get("doc_type") == "regulation"

    # Source of truth + summary sidecar + summary page landed in the wiki.
    assert (kb_dir / "wiki" / "sources" / "regulation.json").exists()
    assert (kb_dir / "wiki" / "sources" / "regulation.summary.json").exists()
    assert (kb_dir / "wiki" / "summaries" / "regulation.md").exists()

    # Registry records type=regulation plus provenance from meta.yaml.
    hashes = json.loads((kb_dir / ".openkb" / "hashes.json").read_text())
    (_, meta), = hashes.items()
    assert meta["type"] == "regulation"
    assert meta["doc_name"] == "regulation"
    assert meta.get("sha256")
