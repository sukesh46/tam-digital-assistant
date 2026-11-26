"""build_helpers.py - the ONLY deck-building API the model may use.

Uploaded into the AgentCore Code Interpreter session at start. The model's
generated code does:  from build_helpers import *   and then calls these
functions. Keeping the surface small is deliberate: Nova Micro has a 10K output
token cap and is weak at free-form python-pptx, so every function here does a
whole job (layout choice, placement, fonts, native chart/table) in one call.

Rules baked in (see references/python-pptx-rules.md):
  * The template's slides are deleted at start; only its LAYOUTS are used.
  * Charts and tables are NATIVE (editable), never pictures.
  * Every function is defensive: bad/missing data -> a visible 'insufficient
    data' panel, never an exception that kills the deck.
"""
from __future__ import annotations

import json
from typing import Iterable, Sequence

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

# ---- design tokens (keep in sync with references/design-tokens.md) ----------
NAVY = RGBColor(0x23, 0x2F, 0x3E)
NAVY_DEEP = RGBColor(0x16, 0x1E, 0x2D)
ORANGE = RGBColor(0xFF, 0x99, 0x00)
PURPLE = RGBColor(0x8A, 0x3F, 0xFC)
GREEN = RGBColor(0x1D, 0x81, 0x02)
CYAN = RGBColor(0x00, 0xA1, 0xC9)
RED = RGBColor(0xD1, 0x32, 0x12)
AMBER = RGBColor(0xE8, 0xA4, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x23, 0x2F, 0x3E)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
PANEL = RGBColor(0xF6, 0xF8, 0xFA)
CHART_COLORS = [ORANGE, PURPLE, GREEN, CYAN, RED, AMBER]

# Safe content area measured from the template layouts (inches). Titles occupy
# roughly y=1.0..1.7; the footer rule sits at ~6.75. Never place content outside.
CONTENT_TOP = 2.0
CONTENT_BOTTOM = 6.5
CONTENT_H = CONTENT_BOTTOM - CONTENT_TOP

TEMPLATE_PATH = "template.pptx"  # runtime uploads it next to this file
_PRS: Presentation | None = None
_LOG: list[str] = []


# ---- lifecycle ---------------------------------------------------------------
def start_deck(template_path: str = TEMPLATE_PATH) -> str:
    """Open the template, delete every existing slide, keep masters/layouts."""
    global _PRS
    _PRS = Presentation(template_path)
    sldIdLst = _PRS.slides._sldIdLst
    for sldId in list(sldIdLst):
        _PRS.part.drop_rel(sldId.rId)
        sldIdLst.remove(sldId)
    _LOG.clear()
    return f"deck started: {len(_PRS.slide_layouts)} layouts available"


def _prs() -> Presentation:
    if _PRS is None:
        start_deck()
    return _PRS  # type: ignore[return-value]


def list_layouts() -> str:
    out = []
    for lo in _prs().slide_layouts:
        phs = [f"{p.placeholder_format.idx}:{p.placeholder_format.type}".replace("PP_PLACEHOLDER.", "")
               for p in lo.placeholders]
        out.append(f"{lo.name} -> {phs}")
    return "\n".join(out)


def save_deck(path: str = "qbr.pptx") -> str:
    _prs().save(path)
    return path


def slide_count() -> int:
    """Current number of slides in the in-memory deck."""
    return len(_prs().slides)


def _layout(name: str):
    for lo in _prs().slide_layouts:
        if lo.name == name:
            return lo
    _LOG.append(f"layout '{name}' not found, using 'Title Only_1'")
    for lo in _prs().slide_layouts:
        if lo.name == "Title Only_1":
            return lo
    return _prs().slide_layouts[0]


def new_slide(layout_name: str = "Title Only_1"):
    return _prs().slides.add_slide(_layout(layout_name))


# ---- text primitives ------------------------------------------------------------
def set_title(slide, text: str) -> None:
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == 0:
            sh.text_frame.text = text
            return
    add_text(slide, text, 0.6, 0.4, 12.0, 0.9, size=28, bold=True, color=NAVY)


def fill_placeholder(slide, idx: int, lines: Sequence[str] | str) -> bool:
    """Fill a placeholder by idx using run-level text. False if idx missing."""
    lines = [lines] if isinstance(lines, str) else list(lines)
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == idx and sh.has_text_frame:
            tf = sh.text_frame
            tf.clear()
            for i, line in enumerate(lines):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                r = p.add_run()
                r.text = str(line)
            return True
    return False


def add_text(slide, text, left, top, width, height, size=14, bold=False,
             color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = str(text)
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return tb


def add_bullets(slide, bullets: Iterable[str], left, top, width, height, size=14, color=INK):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = "• " + str(b)
        r.font.size = Pt(size)
        r.font.color.rgb = color
    return tb


# ---- native tables / charts -------------------------------------------------------
def add_table(slide, headers: Sequence[str], rows: Sequence[Sequence], left=0.6, top=CONTENT_TOP,
              width=12.0, row_h=0.34, font=11, col_widths: Sequence[float] | None = None):
    rows = [list(r) for r in rows][:12]  # hard cap: keep slides legible
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top),
                                   Inches(width), Inches(row_h * (len(rows) + 1)))
    tbl = shape.table
    if col_widths:
        for i, w in enumerate(col_widths):
            tbl.columns[i].width = Inches(w)
    for c, h in enumerate(headers):
        cell = tbl.cell(0, c)
        cell.text = str(h)
        cell.fill.solid(); cell.fill.fore_color.rgb = ORANGE
        run = cell.text_frame.paragraphs[0].runs[0]
        run.font.bold = True; run.font.size = Pt(font); run.font.color.rgb = WHITE
    for r, row in enumerate(rows, start=1):
        for c, v in enumerate(row):
            cell = tbl.cell(r, c)
            cell.text = "" if v is None else str(v)
            cell.fill.solid(); cell.fill.fore_color.rgb = NAVY if r % 2 else NAVY_DEEP
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(font); run.font.color.rgb = WHITE
    return shape


def _chart(slide, ctype, categories, series: dict, left, top, width, height, legend=True):
    cd = CategoryChartData()
    cd.categories = [str(c) for c in categories]
    for name, vals in series.items():
        cd.add_series(name, [0 if v is None else float(v) for v in vals])
    gf = slide.shapes.add_chart(ctype, Inches(left), Inches(top), Inches(width), Inches(height), cd)
    ch = gf.chart
    ch.has_legend = legend
    if legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    return ch


def add_bar_chart(slide, categories, series: dict, left=0.6, top=CONTENT_TOP, width=7.5, height=CONTENT_H,
                  stacked=False, title: str | None = None):
    ctype = XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED
    ch = _chart(slide, ctype, categories, series, left, top, width, height, legend=len(series) > 1)
    for i, s in enumerate(ch.plots[0].series):
        s.format.fill.solid(); s.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
    if title:
        ch.has_title = True; ch.chart_title.text_frame.text = title
    return ch


def add_line_chart(slide, categories, series: dict, left=0.6, top=CONTENT_TOP, width=7.5, height=CONTENT_H):
    ch = _chart(slide, XL_CHART_TYPE.LINE_MARKERS, categories, series, left, top, width, height,
                legend=len(series) > 1)
    for i, s in enumerate(ch.plots[0].series):
        s.format.line.color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
    return ch


def add_pie_chart(slide, categories, values, left=0.6, top=CONTENT_TOP, width=5.0, height=CONTENT_H):
    ch = _chart(slide, XL_CHART_TYPE.PIE, categories, {"Share": values}, left, top, width, height)
    for i, pt in enumerate(ch.plots[0].series[0].points):
        pt.format.fill.solid(); pt.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
    return ch


# ---- composite blocks ----------------------------------------------------------------
def add_kpi_row(slide, items: Sequence[tuple[str, str]], top=CONTENT_TOP, left=0.6, width=12.0, height=1.1):
    """items = [(label, value), ...] -> tiles. Value is a pre-formatted string."""
    n = max(len(items), 1)
    gap = 0.2
    w = (width - gap * (n - 1)) / n
    for i, (label, value) in enumerate(items):
        x = left + i * (w + gap)
        box = slide.shapes.add_shape(1, Inches(x), Inches(top), Inches(w), Inches(height))
        box.fill.solid(); box.fill.fore_color.rgb = NAVY
        box.line.fill.background()
        add_text(slide, label.upper(), x + 0.15, top + 0.08, w - 0.3, 0.3, size=10, color=WHITE)
        add_text(slide, value, x + 0.15, top + 0.4, w - 0.3, 0.6, size=24, bold=True, color=ORANGE)


def add_insights_box(slide, bullets: Sequence[str], left=8.4, top=CONTENT_TOP, width=4.2, height=CONTENT_H):
    box = slide.shapes.add_shape(1, Inches(left), Inches(top), Inches(width), Inches(height))
    box.fill.solid(); box.fill.fore_color.rgb = NAVY
    box.line.fill.background()
    add_text(slide, "Insights", left + 0.2, top + 0.15, width - 0.4, 0.4, size=16, bold=True, color=ORANGE)
    add_bullets(slide, [str(b) for b in bullets][:6], left + 0.2, top + 0.65, width - 0.4,
                height - 0.8, size=12, color=WHITE)


def add_insufficient_data(slide, source: str, reason: str, how_to_enable: str = "",
                          left=0.6, top=CONTENT_TOP + 0.1, width=12.0, height=3.2):
    """The standard 'we could not collect this' panel. NEVER invent numbers."""
    box = slide.shapes.add_shape(1, Inches(left), Inches(top), Inches(width), Inches(height))
    box.fill.solid(); box.fill.fore_color.rgb = PANEL
    box.line.color.rgb = AMBER
    add_text(slide, "Insufficient data", left + 0.3, top + 0.2, width - 0.6, 0.5, size=22, bold=True, color=AMBER)
    add_text(slide, f"Source: {source}", left + 0.3, top + 0.8, width - 0.6, 0.4, size=14, bold=True, color=INK)
    add_text(slide, reason, left + 0.3, top + 1.25, width - 0.6, 0.9, size=14, color=INK)
    if how_to_enable:
        add_text(slide, f"To include this section: {how_to_enable}", left + 0.3, top + 2.2,
                 width - 0.6, 0.8, size=12, color=MUTED)


# ---- slide recipes (one call = one finished slide) ---------------------------------------
def slide_cover(title: str, subtitle: str = ""):
    s = new_slide("Title Slide_1")
    set_title(s, title)
    fill_placeholder(s, 10, subtitle)
    return s


def slide_agenda(items: Sequence[str]):
    s = new_slide("Title and Content_2")
    set_title(s, "Agenda")
    fill_placeholder(s, 10, list(items))
    return s


def slide_section(title: str):
    s = new_slide("Section header_2")
    set_title(s, title)
    return s


def slide_closing(title: str = "Thank you", body: str = ""):
    s = new_slide("68_Custom Layout")
    set_title(s, title)
    if body:
        fill_placeholder(s, 10, body)
    return s


def slide_chart_with_insights(title, categories, series: dict, insights: Sequence[str],
                              kind="bar", stacked=False):
    s = new_slide("Title Only_1")
    set_title(s, title)
    if not categories or not series:
        add_insufficient_data(s, title, "No data points were returned for this period.")
        return s
    if kind == "line":
        add_line_chart(s, categories, series)
    else:
        add_bar_chart(s, categories, series, stacked=stacked)
    add_insights_box(s, insights)
    return s


def slide_table(title, headers, rows, note: str = ""):
    s = new_slide("Title Only_1")
    set_title(s, title)
    if not rows:
        add_insufficient_data(s, title, "No rows were returned for this period.")
        return s
    add_table(s, headers, rows)
    if note:
        add_text(s, note, 0.6, 6.45, 12.0, 0.3, size=10, color=MUTED)
    return s


def slide_insufficient(title: str, source: str, reason: str, how_to_enable: str = ""):
    s = new_slide("Title Only_1")
    set_title(s, title)
    add_insufficient_data(s, source, reason, how_to_enable)
    return s


# ---- QA ----------------------------------------------------------------------------------
def prune_empty_placeholders() -> int:
    n = 0
    for slide in _prs().slides:
        for sh in list(slide.placeholders):
            if sh.has_text_frame and not sh.text_frame.text.strip():
                sh._element.getparent().remove(sh._element)
                n += 1
    return n


def check_deck() -> str:
    """Return a JSON report: out-of-bounds shapes, very long text, slide count."""
    W, H = _prs().slide_width, _prs().slide_height
    issues = []
    for i, slide in enumerate(_prs().slides, start=1):
        for sh in slide.shapes:
            if sh.left is None or sh.width is None:
                continue
            if sh.left < 0 or sh.top < 0 or sh.left + sh.width > W or sh.top + sh.height > H:
                issues.append(f"slide {i}: '{sh.name}' extends beyond the slide")
            if sh.has_text_frame and len(sh.text_frame.text) > 700:
                issues.append(f"slide {i}: '{sh.name}' has {len(sh.text_frame.text)} chars (too much)")
    return json.dumps({"slides": len(_prs().slides), "issues": issues, "notes": _LOG})
