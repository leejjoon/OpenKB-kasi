#!/usr/bin/env python3
"""Render a KASI regulation (원규) JSON file to structure-preserving Markdown.

The JSON format is documented in
``skills/research/llm-wiki-kasi/references/kasi-regulation-json.md``. These are
regulations, so the numbering (조/항/호/목, 장/절, 별표) is load-bearing and must
never be lost or auto-renumbered. We therefore keep every literal marker as
*text* (never as Markdown ordered-list syntax) and reconstruct the chapter/section
grouping from the per-article ``장``/``절`` objects.

Dual use:
  - CLI:    ``python3 render_regulation.py FILE.json [--toc | --chapter N [--section M] | --byeolpyo N | --article N]``
  - module: ``from render_regulation import load, build_toc, render_regulation``
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------- #
# Body markers. Each line in 본문 may begin with one of these. Level 0 is the
# outermost (항 ①②③); deeper levels nest under it. Markers are kept verbatim in
# the output text — only the nesting depth is derived from them.
#   항 ①-⑮  → level 0   (circled numbers)
#   호 1. 2. → level 1
#   목 가. 나.→ level 2
#   1) 2)    → level 3
#   가) 나)  → level 4
# --------------------------------------------------------------------------- #
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮"

_LINE_MARKERS = [
    # (level, compiled regex capturing (marker, rest))
    (0, re.compile(r"^([" + _CIRCLED + r"])\s*(.*)$")),
    (1, re.compile(r"^(\d+\.)\s*(.*)$")),
    (2, re.compile(r"^([가-힣]\.)\s*(.*)$")),
    (3, re.compile(r"^(\d+\))\s*(.*)$")),
    (4, re.compile(r"^([가-힣]\))\s*(.*)$")),
]


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def load(path) -> dict:
    """Read and parse a regulation JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _as_doc(doc_or_path) -> dict:
    """Accept either an already-loaded dict or a path."""
    if isinstance(doc_or_path, dict):
        return doc_or_path
    return load(doc_or_path)


def _latest_date(doc: dict) -> str | None:
    """Latest 제정/개정 date string, for the meta line."""
    hist = doc.get("제정개정") or []
    return hist[-1]["내용"] if hist else None


# --------------------------------------------------------------------------- #
# Body parsing / rendering
# --------------------------------------------------------------------------- #
def parse_body(text: str) -> list[dict]:
    """Parse a 본문 string into a flat list of ``{level, marker, text}`` nodes.

    Lines with no recognized leading marker are *continuation* lines: they are
    appended to the most recent node's text (joined with a space), preserving
    inline amendment markers like ``<개정 ...>``. A body with no markers at all
    becomes a single level-0 node with an empty marker.
    """
    nodes: list[dict] = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        matched = False
        for level, pat in _LINE_MARKERS:
            m = pat.match(line)
            if m:
                nodes.append({"level": level, "marker": m.group(1), "text": m.group(2).strip()})
                matched = True
                break
        if matched:
            continue
        # continuation line
        if nodes:
            sep = " " if nodes[-1]["text"] else ""
            nodes[-1]["text"] += sep + line
        else:
            nodes.append({"level": 0, "marker": "", "text": line})
    return nodes


def render_body(text: str) -> list[str]:
    """Render a 본문 string as Markdown lines (nested bullets, Approach B)."""
    nodes = parse_body(text)
    if not nodes:
        return []
    # A single unmarked node renders as a plain paragraph, not a bullet.
    if len(nodes) == 1 and not nodes[0]["marker"]:
        return [nodes[0]["text"]]

    out: list[str] = []
    for n in nodes:
        indent = "    " * n["level"]
        if n["level"] == 0 and n["marker"]:
            # 항: bold the circled marker
            out.append(f"{indent}- **{n['marker']}** {n['text']}".rstrip())
        elif n["marker"]:
            # 호/목/...: keep the literal marker as leading text
            out.append(f"{indent}- {n['marker']} {n['text']}".rstrip())
        else:
            out.append(f"{indent}- {n['text']}".rstrip())
    return out


# --------------------------------------------------------------------------- #
# HTML table handling (별표/별지 표 and inline 조.표)
#
# Hybrid policy:
#   - 1×1 single-cell tables are not data — they are framed text. Unwrap to a
#     blockquote.
#   - Clean rectangular grids (no rowspan/colspan, uniform column count) → real
#     Markdown tables; in-cell line breaks kept as <br> (GitHub renders them).
#   - Anything with merged cells (rowspan/colspan) or ragged shape → emit the
#     original HTML verbatim, since Markdown tables cannot express merged cells.
# --------------------------------------------------------------------------- #
_TR_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_SPAN_RE = re.compile(r"\b(rowspan|colspan)\b", re.I)


def _cell_lines(cell_html: str) -> list[str]:
    """Strip a cell's HTML to plain text lines (split on <br> and newlines)."""
    lines: list[str] = []
    for part in _BR_RE.split(cell_html):
        text = html.unescape(_TAG_RE.sub("", part))
        lines.extend(s.strip() for s in text.split("\n"))
    cleaned = [s for s in lines if s]
    return cleaned or [""]


def render_table(tbl: str) -> list[str]:
    """Render one HTML ``<table>`` string per the hybrid policy above."""
    tbl = tbl.strip()
    rows = [_CELL_RE.findall(r) for r in _TR_RE.findall(tbl)]
    has_span = bool(_SPAN_RE.search(tbl))
    col_counts = {len(r) for r in rows}

    # 1×1 framed text → blockquote
    if not has_span and len(rows) == 1 and col_counts == {1}:
        return [(f"> {ln}" if ln else ">") for ln in _cell_lines(rows[0][0])] + [""]

    # clean rectangular grid → Markdown table (first row treated as header)
    if rows and not has_span and len(col_counts) == 1 and next(iter(col_counts)) >= 1:
        ncol = next(iter(col_counts))

        def fmt(cell: str) -> str:
            return "<br>".join(ln.replace("|", r"\|") for ln in _cell_lines(cell))

        out = ["| " + " | ".join(fmt(c) for c in rows[0]) + " |",
               "| " + " | ".join(["---"] * ncol) + " |"]
        out += ["| " + " | ".join(fmt(c) for c in r) + " |" for r in rows[1:]]
        return out + [""]

    # merged cells or ragged → keep verbatim HTML
    return [tbl, ""]


# --------------------------------------------------------------------------- #
# Article grouping by 장/절
# --------------------------------------------------------------------------- #
def _group_articles(articles: list[dict]) -> list[dict]:
    """Group a flat 조 array into chapters → sections → articles.

    Grouping keys strictly off the data's ``(장.번호, 절.번호)``. Note: in the
    sample corpus a 절 can carry over into a new 장 (e.g. 조71 is 장4 but still
    carries 절3) — we render exactly what the data says rather than "fixing" it.
    Returns a list of chapter dicts; ``번호``/``제목`` are ``None`` for the
    no-chapter (flat) case.
    """
    chapters: list[dict] = []
    cur_ch = cur_sec = None
    for a in articles:
        ch = a.get("장")
        sec = a.get("절")
        ch_key = ch["번호"] if ch else None
        if not chapters or ch_key != cur_ch:
            cur_ch = ch_key
            cur_sec = object()  # force a new section on chapter change
            chapters.append({
                "번호": ch["번호"] if ch else None,
                "제목": ch["제목"] if ch else None,
                "sections": [],
            })
        sec_key = sec["번호"] if sec else None
        chap = chapters[-1]
        if not chap["sections"] or sec_key != cur_sec:
            cur_sec = sec_key
            chap["sections"].append({
                "번호": sec["번호"] if sec else None,
                "제목": sec["제목"] if sec else None,
                "articles": [],
            })
        chap["sections"][-1]["articles"].append(a)
    return chapters


def _article_md(a: dict, level: int) -> list[str]:
    """Render one 조 as Markdown: heading at ``level`` + nested body."""
    hashes = "#" * level
    title = a.get("제목") or ""
    head = f"{hashes} 제{a['조번호']}조({title})" if title else f"{hashes} 제{a['조번호']}조"
    amend = a.get("개정이력") or []
    if amend:
        head += " " + " ".join(amend)
    out = [head, ""]
    body = render_body(a.get("본문", ""))
    if body:
        out += body
        out.append("")
    # Some articles carry HTML tables directly (조.표), e.g. fee schedules.
    for tbl in a.get("표") or []:
        out += render_table(tbl)
    return out


def _render_articles(articles: list[dict], *, base_level: int) -> list[str]:
    """Render grouped articles. ``base_level`` is the heading level for chapters."""
    out: list[str] = []
    chapters = _group_articles(articles)
    flat = len(chapters) == 1 and chapters[0]["번호"] is None
    for chap in chapters:
        art_level = base_level
        if chap["번호"] is not None:
            out.append(f"{'#' * base_level} 제{chap['번호']}장 {chap['제목']}".rstrip())
            out.append("")
            art_level = base_level + 1
        for sec in chap["sections"]:
            sec_art_level = art_level
            if sec["번호"] is not None:
                out.append(f"{'#' * art_level} 제{sec['번호']}절 {sec['제목']}".rstrip())
                out.append("")
                sec_art_level = art_level + 1
            for a in sec["articles"]:
                out += _article_md(a, sec_art_level)
    return out


# --------------------------------------------------------------------------- #
# 별표 / 부칙 / 제정개정 / 이미지
# --------------------------------------------------------------------------- #
def _byeolpyo_heading(b: dict, level: int) -> str:
    hashes = "#" * level
    kind = b.get("구분", "별표")
    num = str(b.get("번호", "")).strip()
    title = b.get("제목") or ""
    # 별표 are plain-digit numbered → "별표 1. 제목"; 별지 numbers already read like
    # "제1호서식" → "별지 제1호서식 제목" (no period).
    sep = ". " if num.isdigit() else " "
    label = f"{kind} {num}".strip()
    head = f"{hashes} {label}{sep}{title}".rstrip() if title else f"{hashes} {label}"
    if b.get("삭제"):
        head += " *(삭제)*"
    amend = b.get("개정이력") or []
    if isinstance(amend, list) and amend:
        head += " " + " ".join(amend)
    return head


def _byeolpyo_md(b: dict, level: int) -> list[str]:
    out = [_byeolpyo_heading(b, level), ""]
    if b.get("삭제"):
        return out  # repealed: heading only, body intentionally skipped
    body = (b.get("본문") or "").strip()
    if body:
        for line in body.split("\n"):
            out.append(line.rstrip())
        out.append("")
    for tbl in b.get("표") or []:
        out += render_table(tbl)
    return out


def _addenda_md(doc: dict, level: int) -> list[str]:
    addenda = doc.get("부칙") or []
    if not addenda:
        return []
    out = [f"{'#' * level} 부칙", ""]
    for ad in addenda:
        note = ad.get("date_note") or ""
        out.append(f"{'#' * (level + 1)} 부칙 {note}".rstrip())
        out.append("")
        body = (ad.get("본문") or "").strip()
        if body:
            for line in body.split("\n"):
                out.append(line.rstrip())
            out.append("")
    return out


def _history_md(doc: dict, level: int) -> list[str]:
    hist = doc.get("제정개정") or []
    if not hist:
        return []
    out = [f"{'#' * level} 제정·개정", ""]
    for h in hist:
        out.append(f"- {h.get('구분', '')} {h.get('내용', '')}".rstrip())
    out.append("")
    return out


def _images_md(doc: dict, level: int) -> list[str]:
    images = doc.get("이미지") or []
    if not images:
        return []
    out = [f"{'#' * level} 이미지", ""]
    for i, img in enumerate(images, 1):
        name = f"img{i:02d}"
        rel = "../../raw/regulation_image/" + img["file"]  # path is relative to regulation_image/
        # Angle-bracket the URL: these paths contain spaces (CommonMark <...> form).
        if (img.get("format") or "").lower() in ("png", "jpg", "jpeg", "bmp"):
            out.append(f"![{name}](<{rel}>)")
        else:
            # OLE objects etc. can't be embedded by most renderers — link instead.
            out.append(f"- [{name} ({img.get('format', '?')})](<{rel}>)")
        out.append("")
    return out


# --------------------------------------------------------------------------- #
# Top-level render
# --------------------------------------------------------------------------- #
def _meta_line(doc: dict) -> str:
    bits = []
    code = doc.get("원규분류기호")
    if code:
        bits.append(f"원규분류기호 `{code}`")
    if doc.get("조_수") is not None:
        bits.append(f"조 {doc['조_수']}")
    if doc.get("별표_수"):
        bits.append(f"별표 {doc['별표_수']}")
    latest = _latest_date(doc)
    if latest:
        bits.append(f"최종개정 {latest}")
    return " · ".join(bits)


def _find_appendix(doc: dict, kind: str, num) -> dict:
    """Find one appendix entry by 구분 (별표/별지) and 번호. Raises LookupError."""
    for b in doc.get("별표") or []:
        if b.get("구분") == kind and str(b.get("번호")) == str(num):
            return b
    raise LookupError(f"{kind} 번호 {num} not found")


def render_regulation(doc_or_path, *, chapter=None, section=None,
                      byeolpyo=None, byeolji=None, article=None) -> str:
    """Render the regulation to Markdown, optionally limited to one group.

    Selectors are mutually exclusive; ``section`` requires ``chapter``. With no
    selector, renders the whole document. ``byeolpyo``/``byeolji`` select one
    appendix of that kind by 번호. Raises ``ValueError`` / ``LookupError`` on
    bad selectors.
    """
    doc = _as_doc(doc_or_path)
    if section is not None and chapter is None:
        raise ValueError("--section requires --chapter")

    # ---- single 별표 / 별지 ----------------------------------------------
    if byeolpyo is not None:
        return "\n".join(_byeolpyo_md(_find_appendix(doc, "별표", byeolpyo), 1)).rstrip() + "\n"
    if byeolji is not None:
        return "\n".join(_byeolpyo_md(_find_appendix(doc, "별지", byeolji), 1)).rstrip() + "\n"

    # ---- single 조 -------------------------------------------------------
    if article is not None:
        for a in doc.get("조") or []:
            if str(a.get("조번호")) == str(article):
                return "\n".join(_article_md(a, 1)).rstrip() + "\n"
        raise LookupError(f"조 번호 {article} not found")

    # ---- one chapter (optionally one section within it) ------------------
    if chapter is not None:
        chapters = _group_articles(doc.get("조") or [])
        chap = next((c for c in chapters if str(c["번호"]) == str(chapter)), None)
        if chap is None:
            raise LookupError(f"장 번호 {chapter} not found")
        out = [f"# 제{chap['번호']}장 {chap['제목']}".rstrip(), ""]
        secs = chap["sections"]
        if section is not None:
            sec = next((s for s in secs if str(s["번호"]) == str(section)), None)
            if sec is None:
                raise LookupError(f"절 번호 {section} not found in 장 {chapter}")
            secs = [sec]
        for sec in secs:
            art_level = 2
            if sec["번호"] is not None:
                out.append(f"## 제{sec['번호']}절 {sec['제목']}".rstrip())
                out.append("")
                art_level = 3
            for a in sec["articles"]:
                out += _article_md(a, art_level)
        return "\n".join(out).rstrip() + "\n"

    # ---- whole document --------------------------------------------------
    out = [f"# {doc.get('title', '')}".rstrip(), ""]
    meta = _meta_line(doc)
    if meta:
        out += [meta, ""]
    out += _render_articles(doc.get("조") or [], base_level=2)

    # The 별표 array mixes 별표 and 별지 (구분); render them as separate sections.
    appendices = doc.get("별표") or []
    for kind in ("별표", "별지"):
        group = [b for b in appendices if b.get("구분") == kind]
        if group:
            out += [f"## {kind}", ""]
            for b in group:
                out += _byeolpyo_md(b, 3)
    # Any other/unknown 구분 values, kept under their own heading rather than dropped.
    others = [b for b in appendices if b.get("구분") not in ("별표", "별지")]
    if others:
        out += ["## 기타 부록", ""]
        for b in others:
            out += _byeolpyo_md(b, 3)

    out += _addenda_md(doc, 2)
    out += _history_md(doc, 2)
    out += _images_md(doc, 2)
    return "\n".join(out).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# TOC / outline
# --------------------------------------------------------------------------- #
def build_toc(doc_or_path) -> dict:
    """Build a structured outline of the regulation (pure data, no Markdown)."""
    doc = _as_doc(doc_or_path)
    chapters = []
    for chap in _group_articles(doc.get("조") or []):
        sections = []
        loose = []  # articles directly under the chapter (no 절)
        for sec in chap["sections"]:
            arts = [{"조번호": a["조번호"], "제목": a.get("제목", "")} for a in sec["articles"]]
            if sec["번호"] is None:
                loose.extend(arts)
            else:
                sections.append({"번호": sec["번호"], "제목": sec["제목"], "articles": arts})
        chapters.append({
            "번호": chap["번호"], "제목": chap["제목"],
            "sections": sections, "articles": loose,
        })
    def appendix_entries(kind):
        return [
            {"구분": b.get("구분", kind), "번호": b.get("번호"),
             "제목": b.get("제목", ""), "삭제": bool(b.get("삭제"))}
            for b in doc.get("별표") or [] if b.get("구분") == kind
        ]

    return {
        "title": doc.get("title", ""),
        "원규분류기호": doc.get("원규분류기호"),
        "chapters": chapters,
        "별표": appendix_entries("별표"),
        "별지": appendix_entries("별지"),
        "부칙_n": len(doc.get("부칙") or []),
        "제정개정": doc.get("제정개정") or [],
    }


def render_toc(doc_or_path) -> str:
    """Render the outline from :func:`build_toc` as a nested Markdown list."""
    doc = _as_doc(doc_or_path)
    toc = build_toc(doc)
    out = [f"# {toc['title']} — 목차", ""]
    meta = _meta_line(doc)
    if meta:
        out += [meta, ""]

    def art_line(a, indent):
        title = a.get("제목") or ""
        label = f"제{a['조번호']}조({title})" if title else f"제{a['조번호']}조"
        out.append(f"{indent}- {label}")

    flat = len(toc["chapters"]) == 1 and toc["chapters"][0]["번호"] is None
    for chap in toc["chapters"]:
        base = ""
        if chap["번호"] is not None:
            out.append(f"- **제{chap['번호']}장 {chap['제목']}**")
            base = "    "
        for a in chap["articles"]:
            art_line(a, base)
        for sec in chap["sections"]:
            out.append(f"{base}- *제{sec['번호']}절 {sec['제목']}*")
            for a in sec["articles"]:
                art_line(a, base + "    ")
    out.append("")

    for kind in ("별표", "별지"):
        if toc[kind]:
            out += [f"## {kind}", ""]
            for b in toc[kind]:
                num = str(b["번호"] or "")
                sep = ". " if num.isdigit() else " "
                mark = " *(삭제)*" if b["삭제"] else ""
                label = f"{kind} {num}".strip()
                out.append(f"- {label}{sep}{b['제목']}{mark}".rstrip())

    tail = []
    if toc["부칙_n"]:
        tail.append(f"부칙 {toc['부칙_n']}건")
    if toc["제정개정"]:
        tail.append(f"제정·개정 {len(toc['제정개정'])}건")
    if tail:
        out += ["", "## 기타", "", "- " + " · ".join(tail)]
    return "\n".join(out).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# Summaries (read side) — sidecar written by summarize.py
# --------------------------------------------------------------------------- #
def summary_path(json_path) -> Path:
    """Sidecar path for a regulation JSON: ``<stem>.summary.json``."""
    p = Path(json_path)
    return p.with_name(p.stem + ".summary.json")


def load_summaries(json_path):
    """Load the summary sidecar dict, or None if it doesn't exist."""
    sc = summary_path(json_path)
    if not sc.exists():
        return None
    return json.loads(sc.read_text(encoding="utf-8"))


def render_summary(doc_or_path, summaries) -> str:
    """Render stored summaries as Markdown in TOC order (doc summary first)."""
    doc = _as_doc(doc_or_path)
    groups = (summaries or {}).get("groups", {})

    def s(key):
        g = groups.get(key)
        return g.get("summary", "").strip() if g else ""

    out = [f"# {summaries.get('title', doc.get('title', ''))} — 요약", ""]
    meta_bits = []
    if summaries.get("model"):
        meta_bits.append(f"model `{summaries['model']}`")
    if summaries.get("generated_at"):
        meta_bits.append(f"generated {summaries['generated_at']}")
    if meta_bits:
        out += [" · ".join(meta_bits), ""]

    doc_sum = s("doc")
    if doc_sum:
        out += [doc_sum, ""]

    toc = build_toc(doc)
    for ch in toc["chapters"]:
        if ch["번호"] is not None:
            out += [f"## 제{ch['번호']}장 {ch['제목']}", ""]
            cs = s(f"장:{ch['번호']}")
            if cs:
                out += [cs, ""]
            for sec in ch["sections"]:
                out += [f"### 제{sec['번호']}절 {sec['제목']}", ""]
                ss = s(f"절:{ch['번호']}.{sec['번호']}")
                if ss:
                    out += [ss, ""]
    for kind, key_prefix in (("별표", "별표"), ("별지", "별지")):
        items = toc[kind]
        if not items:
            continue
        out += [f"## {kind}", ""]
        for b in items:
            num = str(b["번호"] or "")
            sep = ". " if num.isdigit() else " "
            out += [f"### {kind} {num}{sep}{b['제목']}".rstrip(), ""]
            bs = s(f"{key_prefix}:{b['번호']}")
            if bs:
                out += [bs, ""]
    return "\n".join(out).rstrip() + "\n"


# --------------------------------------------------------------------------- #
# Library facade — verbs mirroring the CLI, for OpenKB's document module.
#
# These give the kasi document module a clean in-process interface that hides
# the sidecar details (``--summary`` reads ``{stem}.summary.json`` behind the
# scenes). They wrap the functions above; the standalone CLI below still works.
# --------------------------------------------------------------------------- #
def summary(json_path) -> str:
    """Render the stored summary as Markdown (== ``--summary``).

    Falls back to the structural outline (``--toc``) when no summary sidecar is
    present next to *json_path*.
    """
    doc = load(json_path)
    summaries = load_summaries(json_path)
    return render_summary(doc, summaries) if summaries else render_toc(doc)


def toc(json_path) -> str:
    """Render the structural outline as Markdown (== ``--toc``)."""
    return render_toc(json_path)


def _parse_selector(selector: str) -> dict:
    """Parse a ``key=value[&key=value]`` selector into render_regulation kwargs.

    Recognized keys map 1:1 onto :func:`render_regulation` parameters:
    ``chapter``, ``section``, ``article``, ``byeolpyo``, ``byeolji``. An empty
    or whitespace selector yields ``{}`` (whole document). Unknown keys raise
    ``ValueError`` so the caller can surface a clear message.
    """
    kwargs: dict = {}
    allowed = {"chapter", "section", "article", "byeolpyo", "byeolji"}
    for part in (selector or "").split("&"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(
                f"bad selector segment {part!r}; expected key=value "
                f"(one of {', '.join(sorted(allowed))})"
            )
        key, _, value = part.partition("=")
        key = key.strip()
        value = value.strip()
        if key not in allowed:
            raise ValueError(
                f"unknown selector key {key!r}; expected one of {', '.join(sorted(allowed))}"
            )
        kwargs[key] = value
    return kwargs


def retrieve(json_path, selector: str) -> str:
    """Render a portion of the regulation selected by *selector*.

    *selector* uses the ``key=value`` grammar parsed by :func:`_parse_selector`
    (e.g. ``"chapter=2"``, ``"chapter=2&section=1"``, ``"article=15"``,
    ``"byeolpyo=3"``). An empty selector renders the whole document.
    :func:`render_regulation` enforces mutual-exclusion / "section requires
    chapter" and raises ``ValueError`` / ``LookupError`` on bad selectors.
    """
    return render_regulation(json_path, **_parse_selector(selector))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Render a KASI regulation JSON to Markdown.")
    p.add_argument("json_path", help="path to a regulation JSON file")
    p.add_argument("--toc", action="store_true", help="print structural outline instead of full body")
    p.add_argument("--summary", action="store_true", help="print stored LLM summaries (see summarize.py)")
    p.add_argument("--json", action="store_true", help="with --toc/--summary, emit raw JSON")
    p.add_argument("--chapter", metavar="N", help="render only 제N장")
    p.add_argument("--section", metavar="M", help="render only 제M절 (requires --chapter)")
    p.add_argument("--byeolpyo", metavar="N", help="render only 별표 N (digit)")
    p.add_argument("--byeolji", metavar="TOKEN", help="render only 별지 TOKEN (e.g. 제1호서식)")
    p.add_argument("--article", metavar="N", help="render only 제N조")
    args = p.parse_args(argv)

    any_selector = any(x is not None for x in
                       (args.chapter, args.section, args.byeolpyo, args.byeolji, args.article))
    if (args.toc or args.summary) and any_selector:
        p.error("--toc/--summary cannot be combined with --chapter/--section/--byeolpyo/--byeolji/--article")
    if args.toc and args.summary:
        p.error("--toc and --summary are mutually exclusive")
    if sum([args.chapter is not None or args.section is not None,
            args.byeolpyo is not None, args.byeolji is not None,
            args.article is not None]) > 1:
        p.error("--chapter/--section, --byeolpyo, --byeolji and --article are mutually exclusive")

    try:
        doc = load(args.json_path)
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {args.json_path}: {e}", file=sys.stderr)
        return 1

    try:
        if args.summary:
            summaries = load_summaries(args.json_path)
            if summaries is None:
                print(f"error: no summary sidecar at {summary_path(args.json_path)}; "
                      f"run summarize.py on this file first", file=sys.stderr)
                return 1
            if args.json:
                sys.stdout.write(json.dumps(summaries, ensure_ascii=False, indent=2) + "\n")
            else:
                sys.stdout.write(render_summary(doc, summaries))
        elif args.toc:
            if args.json:
                sys.stdout.write(json.dumps(build_toc(doc), ensure_ascii=False, indent=2) + "\n")
            else:
                sys.stdout.write(render_toc(doc))
        else:
            sys.stdout.write(render_regulation(
                doc, chapter=args.chapter, section=args.section,
                byeolpyo=args.byeolpyo, byeolji=args.byeolji, article=args.article))
    except (ValueError, LookupError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
