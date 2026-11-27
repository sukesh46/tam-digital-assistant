"""build_helpers.py - the ONLY deck-building API the model may use.  (v2)

Uploaded into the AgentCore Code Interpreter session at start. The model's
generated code does:  from build_helpers import *   and then calls these
functions. Keeping the surface small is deliberate: a small model has a tight
output cap and is weak at free-form python-pptx, so every function here does a
whole job (layout choice, placement, fonts, native chart/table) in one call.

Rules baked in (see references/python-pptx-rules.md):
  * The template's slides are deleted at start; only its LAYOUTS are used.
  * Charts and tables are NATIVE (editable), never pictures.
  * Every function is defensive: bad or missing data produces a visible
    'Insufficient data' panel, never an exception that kills the deck.

v2 additions, and why:
  * The model cannot see a rendered slide, so FIT IS ENFORCED HERE: titles and
    cells shrink, wrap and only then truncate with an ellipsis.
  * Tables NEVER silently drop rows. They page across slides.
  * choose_form() decides chart vs table vs KPI vs text from the data profile,
    so the model cannot chart two data points or thirty categories.
  * Native visual recipes (heatmap, gauge, doughnut, rating chips, timeline,
    progress bar) so illustrations stay editable and on-theme.
  * check_deck() is a real gate: overflow, truncation, font floor, title
    wrapping, visual density, shape overlap and the visual ratio.
  * The right-hand Insights rail is a reserved zone. Content helpers reflow
    into the main column when that rail is claimed, in either call order.
"""
from __future__ import annotations

import json
import math
from typing import Iterable, Sequence

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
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
HAIRLINE = RGBColor(0xD6, 0xDC, 0xE3)

# Series colours. Deliberately 6: past that, a reader cannot tell them apart,
# so charts are capped at MAX_SERIES instead of cycling the palette.
CHART_COLORS = [ORANGE, PURPLE, GREEN, CYAN, RED, AMBER]
MAX_SERIES = 6

# Sequential ramp for heatmaps, lightest to darkest (matches the web UI).
HEAT_RAMP = [
    RGBColor(0xEC, 0xF0, 0xFB),
    RGBColor(0xBC, 0xC9, 0xEE),
    RGBColor(0x75, 0x91, 0xDF),
    RGBColor(0x28, 0x50, 0xC7),
]

# Safe content area measured from the template layouts (inches). Titles occupy
# roughly y=1.0..1.7; the footer rule sits at ~6.75; a decorative bar runs down
# the far right, so content must stay left of x=12.8. Never place content
# outside this box.
SLIDE_W = 13.33
CONTENT_TOP = 2.0
CONTENT_BOTTOM = 6.5
CONTENT_LEFT = 0.6
CONTENT_RIGHT = 12.4
CONTENT_H = CONTENT_BOTTOM - CONTENT_TOP
CONTENT_W = CONTENT_RIGHT - CONTENT_LEFT
FOOTER_Y = 6.45

# Right-hand Insights rail. Charts already default to ~7.5in so they leave this
# free; KPI rows and other full-bleed helpers must yield the same column when
# the rail is claimed (see add_insights_box / main_width).
INSIGHTS_LEFT = 8.4
INSIGHTS_W = 4.0
MAIN_GAP = 0.2
MAIN_W = INSIGHTS_LEFT - MAIN_GAP - CONTENT_LEFT  # 7.6in — beside the rail
# Overlaps smaller than this (in²) are treated as edge-touch, not collisions.
OVERLAP_AREA_MIN = 0.04

MIN_FONT_PT = 10          # never go below this: it is unreadable projected
TITLE_MAX_CHARS = 58      # measured: this template wraps a 28pt title at ~30
TABLE_ROW_H = 0.34
# A renderer will not honour 0.34in once cell padding and an 11pt line are
# taken into account; measured output is ~0.42in. Capacity is computed from
# the measured value, or the last row of every page lands on the footer.
TABLE_ROW_H_RENDERED = 0.42
TABLE_FONT = 11

TEMPLATE_PATH = "template.pptx"  # the runtime uploads it next to this file
_PRS: Presentation | None = None
_LOG: list[str] = []
_COUNTS: dict[str, int] = {}
# Per-slide bookkeeping so check_deck() can report density and the visual
# ratio. Index is the slide number (1-based).
_META: list[dict] = []


# ---- lifecycle ---------------------------------------------------------------
def start_deck(template_path: str = TEMPLATE_PATH) -> str:
    """Open the template, delete every existing slide, keep masters and layouts."""
    global _PRS
    _PRS = Presentation(template_path)
    sldIdLst = _PRS.slides._sldIdLst
    for sldId in list(sldIdLst):
        _PRS.part.drop_rel(sldId.rId)
        sldIdLst.remove(sldId)
    _LOG.clear()
    _META.clear()
    _COUNTS.clear()
    return f"deck started: {len(_PRS.slide_layouts)} layouts available"


def _prs() -> Presentation:
    if _PRS is None:
        start_deck()
    return _PRS  # type: ignore[return-value]


def list_layouts() -> str:
    out = []
    for lo in _prs().slide_layouts:
        phs = [
            f"{p.placeholder_format.idx}:{p.placeholder_format.type}".replace("PP_PLACEHOLDER.", "")
            for p in lo.placeholders
        ]
        out.append(f"{lo.name} -> {phs}")
    return "\n".join(out)


def slide_count() -> int:
    """How many slides exist right now. The harness compares this to the plan."""
    return len(_prs().slides)


def save_deck(path: str = "qbr.pptx") -> str:
    _prs().save(path)
    return path


def _layout(name: str):
    for lo in _prs().slide_layouts:
        if lo.name == name:
            return lo
    _LOG.append(f"layout '{name}' not found, used 'Title Only_1' instead")
    for lo in _prs().slide_layouts:
        if lo.name == "Title Only_1":
            return lo
    return _prs().slide_layouts[0]


def new_slide(layout_name: str = "Title Only_1"):
    s = _prs().slides.add_slide(_layout(layout_name))
    _META.append({
        "visuals": 0,
        "truncated": 0,
        "title_len": 0,
        "layout": layout_name,
        "insights": False,
        "blocks": [],
    })
    return s


def _meta() -> dict:
    if not _META:
        _META.append({
            "visuals": 0,
            "truncated": 0,
            "title_len": 0,
            "layout": "?",
            "insights": False,
            "blocks": [],
        })
    return _META[-1]


def _mark_visual() -> None:
    _meta()["visuals"] += 1


def main_width() -> float:
    """Width available for primary content on the current slide.

    Shrinks to the left of the Insights rail once that rail is claimed, so
    callers that pass no explicit width cannot paint under the rail.
    """
    return MAIN_W if _meta().get("insights") else CONTENT_W


def _shape_ids(slide) -> set[int]:
    return {sh.shape_id for sh in slide.shapes}


def _remove_shapes_by_id(slide, ids: set[int]) -> None:
    for sh in list(slide.shapes):
        if sh.shape_id in ids:
            sh._element.getparent().remove(sh._element)


def _register_block(kind: str, shape_ids: Sequence[int], **args) -> None:
    _meta().setdefault("blocks", []).append({
        "kind": kind,
        "shape_ids": list(shape_ids),
        **args,
    })


def _emu_box(sh) -> tuple[int, int, int, int] | None:
    if sh.left is None or sh.top is None or sh.width is None or sh.height is None:
        return None
    return int(sh.left), int(sh.top), int(sh.width), int(sh.height)


def _overlap_area_sqin(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x_overlap = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    y_overlap = max(0, min(ay + ah, by + bh) - max(ay, by))
    if x_overlap <= 0 or y_overlap <= 0:
        return 0.0
    # 914400 EMU per inch
    return (x_overlap / 914400.0) * (y_overlap / 914400.0)


def _area_sqin(box: tuple[int, int, int, int]) -> float:
    return (box[2] / 914400.0) * (box[3] / 914400.0)


def _nested_or_edge(a: tuple[int, int, int, int], b: tuple[int, int, int, int],
                    area: float) -> bool:
    """True when overlap is intentional composition (label inside a tile) or a hairline touch."""
    if area < OVERLAP_AREA_MIN:
        return True
    aa, ba = _area_sqin(a), _area_sqin(b)
    if aa <= 0 or ba <= 0:
        return True
    # Text sitting inside a KPI/Insights panel is composition, not a collision.
    if area / min(aa, ba) >= 0.80:
        return True
    return False


def _clamp_shapes_out_of_insights(slide, *, exclude_ids: set[int] | None = None) -> None:
    """Shrink or drop unregistered shapes that intrude on the Insights rail."""
    exclude_ids = exclude_ids or set()
    rail_left = Inches(INSIGHTS_LEFT - 0.05)
    for sh in list(slide.shapes):
        if sh.is_placeholder or sh.shape_id in exclude_ids:
            continue
        box = _emu_box(sh)
        if box is None:
            continue
        left, _top, width, _height = box
        right = left + width
        if right <= int(rail_left):
            continue
        if left >= int(rail_left):
            # Wholly inside the rail — would sit under Insights; remove it.
            sh._element.getparent().remove(sh._element)
            continue
        new_w = int(rail_left) - left
        if new_w < int(Inches(0.4)):
            sh._element.getparent().remove(sh._element)
        else:
            sh.width = Emu(new_w)


def _reflow_blocks_for_insights(slide) -> None:
    """Rebuild registered blocks into the main column once Insights is claimed.

    Order-independent: KPI-then-Insights and Insights-then-KPI both end up with
    content beside the rail, not under it.
    """
    meta = _meta()
    blocks = list(meta.get("blocks") or [])
    meta["blocks"] = []
    meta["insights"] = True
    for block in blocks:
        _remove_shapes_by_id(slide, set(block.get("shape_ids") or []))
    for block in blocks:
        kind = block.get("kind")
        if kind == "kpi_row":
            add_kpi_row(
                slide,
                block["items"],
                top=block.get("top", CONTENT_TOP),
                left=block.get("left", CONTENT_LEFT),
                width=MAIN_W,
                height=block.get("height", 1.1),
            )
        else:
            _LOG.append(f"insights reflow: dropped unhandled block kind={kind}")
    _clamp_shapes_out_of_insights(slide)


# ---- fit enforcement ----------------------------------------------------------
# Rough average glyph width as a fraction of point size for Inter-like faces.
# Good enough to catch overflow; check_deck() is the real backstop.
_CHAR_W = 0.52


def fits(text: str, width_in: float, size_pt: float) -> bool:
    """Would this text fit on one line at this width and size?"""
    return len(str(text)) * _CHAR_W * size_pt / 72.0 <= width_in


def shrink_to_fit(text: str, width_in: float, size_pt: float,
                  lines: int = 1, floor: int = MIN_FONT_PT) -> tuple[str, int]:
    """Return (text, point size) that fits. Shrink first, truncate last.

    Truncation is the last resort because a cut-off word loses information the
    reader cannot recover; a slightly smaller font loses nothing.
    """
    text = str(text)
    size = int(size_pt)
    while size > floor and not fits(text, width_in * lines, size):
        size -= 1
    if fits(text, width_in * lines, size):
        return text, size
    budget = max(4, int(width_in * lines * 72.0 / (_CHAR_W * size)))
    _meta()["truncated"] += 1
    # One counter, not one log line per cell: a 47-row table would otherwise
    # bury every real finding under 140 identical notes.
    _COUNTS["truncations"] = _COUNTS.get("truncations", 0) + 1
    _COUNTS["shortest"] = min(_COUNTS.get("shortest", 999), budget)
    return text[: budget - 1].rstrip() + "…", size


# ---- text primitives ----------------------------------------------------------
def set_title(slide, text: str) -> None:
    """Set the slide title, shrinking it so it never pushes into the content."""
    text = str(text).strip()
    _meta()["title_len"] = len(text)
    shown, size = shrink_to_fit(text, 11.4, 28, lines=2, floor=18)
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == 0 and sh.has_text_frame:
            tf = sh.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = shown
            r.font.size = Pt(size)
            return
    add_text(slide, shown, CONTENT_LEFT, 0.4, 11.4, 0.9, size=size, bold=True, color=NAVY)


def fill_placeholder(slide, idx: int, lines: Sequence[str] | str) -> bool:
    """Fill a placeholder by index using run-level text. False if idx is missing."""
    lines = [lines] if isinstance(lines, str) else list(lines)
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == idx and sh.has_text_frame:
            tf = sh.text_frame
            tf.clear()
            tf.word_wrap = True
            for i, line in enumerate(lines):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                r = p.add_run()
                r.text = str(line)
            return True
    return False


def add_text(slide, text, left, top, width, height, size=14, bold=False,
             color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, fit=True):
    if fit:
        max_lines = max(1, int(height * 72 / (size * 1.25)))
        text, size = shrink_to_fit(text, width, size, lines=max_lines)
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
    items = [str(b) for b in bullets]
    # Shrink the whole block rather than letting the last bullet fall off.
    per_line = max(1, int(width * 72 / (_CHAR_W * size)))
    est_lines = sum(max(1, math.ceil(len(b) / per_line)) for b in items)
    cap_lines = max(1, int(height * 72 / (size * 1.35)))
    while size > MIN_FONT_PT and est_lines > cap_lines:
        size -= 1
        per_line = max(1, int(width * 72 / (_CHAR_W * size)))
        est_lines = sum(max(1, math.ceil(len(b) / per_line)) for b in items)
        cap_lines = max(1, int(height * 72 / (size * 1.35)))
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, b in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = "• " + b
        r.font.size = Pt(size)
        r.font.color.rgb = color
    return tb


def add_source_footer(slide, source: str, period: str = "") -> None:
    """Every data slide says where its numbers came from. Non-negotiable:
    a QBR number a TAM cannot source is a number they cannot defend."""
    text = f"Source: {source}" + (f"  |  Period: {period}" if period else "")
    add_text(slide, text, CONTENT_LEFT, FOOTER_Y, CONTENT_W, 0.3, size=10, color=MUTED)


def set_notes(slide, lines: Sequence[str]) -> None:
    """Speaker notes: the facts used and their source, so the TAM can defend
    every figure in the room."""
    tf = slide.notes_slide.notes_text_frame
    tf.text = ""
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = str(line)


# ---- form selection -----------------------------------------------------------
def choose_form(profile: dict, kind: str = "generic") -> str:
    """Decide the visual form from the DATA PROFILE, not from taste.

    kind: "trend" | "share" | "comparison" | "lookup" | "grid" | "target" | "generic"
    Returns: "chart" | "table" | "kpi" | "text"

    Why this is code and not a prompt instruction: a model asked to choose will
    chart everything. A chart of two points, or of thirty categories, is worse
    than the sentence it replaced. Not every row of fetched data earns a visual.
    """
    p = profile or {}
    if not p.get("has_data"):
        return "text"
    rows = int(p.get("row_count", 0) or 0)
    cats = int(p.get("categories_count", 0) or 0)
    points = int(p.get("period_points", 0) or 0)

    if kind == "trend":
        return "chart" if points >= 3 else "kpi"
    if kind == "share":
        return "chart" if cats >= 2 else "kpi"       # caller must top-N to <=5 first
    if kind == "comparison":
        if cats <= 1:
            return "kpi"
        return "chart" if cats <= 8 else "table"
    if kind == "target":
        return "kpi"
    if kind == "grid":
        return "table"                                # a heatmap IS a table here
    if kind == "lookup":
        return "table"
    # generic
    if rows == 0:
        return "text"
    if rows == 1:
        return "kpi"
    if points >= 3:
        return "chart"
    return "table" if rows > 8 else "chart"


def rows_per_slide(row_h: float = TABLE_ROW_H_RENDERED, top: float = CONTENT_TOP) -> int:
    """How many body rows fit between the content top and the footer."""
    usable = (FOOTER_Y - 0.15) - top
    return max(3, int(usable / row_h) - 1)            # -1 for the header row


# ---- native tables ------------------------------------------------------------
def add_table(slide, headers: Sequence[str], rows: Sequence[Sequence], left=CONTENT_LEFT,
              top=CONTENT_TOP, width=CONTENT_W, row_h=TABLE_ROW_H, font=TABLE_FONT,
              col_widths: Sequence[float] | None = None):
    """Draw ONE page of a table. Rows are not capped here; use slide_table_paged
    so nothing is dropped. Cell text is shrunk to fit its column."""
    rows = [list(r) for r in rows]
    if not rows:
        return None
    ncols = len(headers)
    shape = slide.shapes.add_table(
        len(rows) + 1, ncols, Inches(left), Inches(top), Inches(width),
        Inches(row_h * (len(rows) + 1)))
    tbl = shape.table
    if col_widths:
        for i, w in enumerate(col_widths[:ncols]):
            tbl.columns[i].width = Inches(w)
    col_w = [tbl.columns[i].width / 914400 for i in range(ncols)]

    for c, h in enumerate(headers):
        cell = tbl.cell(0, c)
        txt, size = shrink_to_fit(h, col_w[c] - 0.12, font)
        cell.text = txt
        cell.fill.solid()
        cell.fill.fore_color.rgb = ORANGE
        run = cell.text_frame.paragraphs[0].runs[0]
        run.font.bold = True
        run.font.size = Pt(size)
        run.font.color.rgb = WHITE

    for r, row in enumerate(rows, start=1):
        for c in range(ncols):
            v = row[c] if c < len(row) else ""
            cell = tbl.cell(r, c)
            txt, size = shrink_to_fit("" if v is None else str(v), col_w[c] - 0.12, font)
            cell.text = txt
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if r % 2 else NAVY_DEEP
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(size)
                    run.font.color.rgb = WHITE
    _mark_visual()
    return shape


def add_heatmap(slide, row_labels: Sequence[str], col_labels: Sequence[str],
                levels: Sequence[Sequence[int]], left=CONTENT_LEFT, top=CONTENT_TOP,
                width=CONTENT_W, cell_h=0.34, legend: Sequence[str] | None = None):
    """A grid of coloured cells, drawn as a native table so it stays editable.

    levels[r][c] is an index into HEAT_RAMP (0 = lightest). Use this for a
    source-by-account coverage grid: a grid reads faster than any chart, and
    the eye finds the gaps without being told where to look.
    """
    nrows, ncols = len(row_labels), len(col_labels)
    if not nrows or not ncols:
        return None
    # The legend goes ABOVE the grid. Renderers grow table rows to fit their
    # text, so anything positioned below a table by calculation lands on it.
    if legend:
        add_text(slide, "  ".join(f"{i+1}. {t}" for i, t in enumerate(legend)),
                 left, top - 0.32, width, 0.28, size=10, color=MUTED)
    shape = slide.shapes.add_table(nrows + 1, ncols + 1, Inches(left), Inches(top),
                                   Inches(width), Inches(cell_h * (nrows + 1)))
    tbl = shape.table
    label_w = min(3.0, width * 0.28)
    tbl.columns[0].width = Inches(label_w)
    rest = (width - label_w) / ncols
    for c in range(1, ncols + 1):
        tbl.columns[c].width = Inches(rest)

    def _set(cell, text, bold=False, fill=None, color=INK, size=10, cell_w=None):
        txt, sz = shrink_to_fit(text, (cell_w if cell_w else rest) - 0.08, size)
        cell.text = txt
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill if fill is not None else WHITE
        for p in cell.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER
            for run in p.runs:
                run.font.size = Pt(sz)
                run.font.bold = bold
                run.font.color.rgb = color

    _set(tbl.cell(0, 0), "", fill=WHITE, cell_w=label_w)
    for c, cl in enumerate(col_labels, start=1):
        _set(tbl.cell(0, c), str(cl), bold=True, fill=PANEL)
    for r, rl in enumerate(row_labels, start=1):
        _set(tbl.cell(r, 0), str(rl), bold=True, fill=PANEL, color=INK, cell_w=label_w)
        for c in range(1, ncols + 1):
            lv = 0
            try:
                lv = int(levels[r - 1][c - 1])
            except Exception:
                lv = 0
            lv = max(0, min(lv, len(HEAT_RAMP) - 1))
            # Dark cells need light text; keep contrast readable either way.
            _set(tbl.cell(r, c), "", fill=HEAT_RAMP[lv],
                 color=WHITE if lv >= 2 else INK)
    _mark_visual()
    return shape


# ---- native charts ------------------------------------------------------------
def _clip_series(series: dict) -> dict:
    """Cap the series count. Past MAX_SERIES the colours stop being
    distinguishable, so extra series are dropped loudly rather than drawn."""
    if len(series) <= MAX_SERIES:
        return series
    keep = dict(list(series.items())[:MAX_SERIES])
    _LOG.append(f"chart capped at {MAX_SERIES} series, dropped {len(series) - MAX_SERIES}")
    return keep


def _chart(slide, ctype, categories, series: dict, left, top, width, height,
           legend=True, number_format: str | None = None):
    series = _clip_series(series)
    cd = CategoryChartData()
    cd.categories = [str(c) for c in categories]
    for name, vals in series.items():
        cd.add_series(str(name), [None if v is None else float(v) for v in vals])
    gf = slide.shapes.add_chart(ctype, Inches(left), Inches(top), Inches(width),
                                Inches(height), cd)
    ch = gf.chart
    ch.has_legend = legend
    if legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    try:
        ch.font.size = Pt(11)
        va = ch.value_axis
        va.has_major_gridlines = True
        va.format.line.color.rgb = HAIRLINE
        if number_format:
            va.tick_labels.number_format = number_format
            va.tick_labels.number_format_is_linked = False
        va.tick_labels.font.size = Pt(10)
        ca = ch.category_axis
        ca.tick_labels.font.size = Pt(10)
    except Exception:              # pie and doughnut have no value axis
        pass
    _mark_visual()
    return ch


def add_bar_chart(slide, categories, series: dict, left=CONTENT_LEFT, top=CONTENT_TOP,
                  width=7.5, height=CONTENT_H, stacked=False, title: str | None = None,
                  number_format: str = '#,##0'):
    ctype = XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED
    ch = _chart(slide, ctype, categories, series, left, top, width, height,
                legend=len(series) > 1, number_format=number_format)
    for i, s in enumerate(ch.plots[0].series):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
    if title:
        ch.has_title = True
        ch.chart_title.text_frame.text = str(title)
    return ch


def add_line_chart(slide, categories, series: dict, left=CONTENT_LEFT, top=CONTENT_TOP,
                   width=7.5, height=CONTENT_H, number_format: str = '#,##0'):
    ch = _chart(slide, XL_CHART_TYPE.LINE_MARKERS, categories, series, left, top,
                width, height, legend=len(series) > 1, number_format=number_format)
    for i, s in enumerate(ch.plots[0].series):
        s.format.line.color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
        s.format.line.width = Pt(2.25)
    return ch


def add_pie_chart(slide, categories, values, left=CONTENT_LEFT, top=CONTENT_TOP,
                  width=5.0, height=CONTENT_H, doughnut=False):
    """Pie or doughnut. Caller must have reduced to at most 5 slices plus
    'Other' first: beyond that nobody can compare the wedges."""
    ctype = XL_CHART_TYPE.DOUGHNUT if doughnut else XL_CHART_TYPE.PIE
    ch = _chart(slide, ctype, categories, {"Share": values}, left, top, width, height)
    for i, pt in enumerate(ch.plots[0].series[0].points):
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
    try:
        pl = ch.plots[0]
        pl.has_data_labels = True
        pl.data_labels.number_format = '0.0%'
        pl.data_labels.number_format_is_linked = False
        pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        pl.data_labels.font.size = Pt(10)
    except Exception:
        pass
    return ch


def add_doughnut_chart(slide, categories, values, **kw):
    return add_pie_chart(slide, categories, values, doughnut=True, **kw)


def add_gauge(slide, label: str, percent: float, left=CONTENT_LEFT, top=CONTENT_TOP,
              size=3.0, target: float | None = None):
    """A single headline percentage as a doughnut with two segments.

    Use for at most one or two figures in a whole deck (Savings Plan coverage,
    say). A gauge for every percentage is noise; a KPI tile says the same thing
    in a quarter of the space.
    """
    pct = max(0.0, min(float(percent), 100.0))
    ch = _chart(slide, XL_CHART_TYPE.DOUGHNUT, ["Covered", "Not covered"],
                {"g": [pct, 100 - pct]}, left, top, size, size, legend=False)
    ch.has_title = False          # otherwise the series name prints above it
    pts = ch.plots[0].series[0].points
    pts[0].format.fill.solid()
    pts[0].format.fill.fore_color.rgb = HEAT_RAMP[3]
    pts[1].format.fill.solid()
    pts[1].format.fill.fore_color.rgb = HEAT_RAMP[0]
    add_text(slide, f"{pct:.0f}%", left, top + size / 2 - 0.35, size, 0.6,
             size=26, bold=True, color=INK, align=PP_ALIGN.CENTER)
    sub = label if target is None else f"{label} (target {target:.0f}%)"
    # Sit fully below the doughnut — a straddling label trips the overlap gate.
    add_text(slide, sub, left, top + size + 0.05, size, 0.35, size=11,
             color=MUTED, align=PP_ALIGN.CENTER)
    return ch


def add_progress_bar(slide, label: str, percent: float, left=CONTENT_LEFT, top=CONTENT_TOP,
                     width=5.0, height=0.3):
    """Two rectangles. Cheaper than a chart and reads instantly for 'x of y'."""
    pct = max(0.0, min(float(percent), 100.0))
    bg = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top),
                                Inches(width), Inches(height))
    bg.fill.solid()
    bg.fill.fore_color.rgb = HEAT_RAMP[0]
    bg.line.fill.background()
    if pct > 0:
        fg = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top),
                                    Inches(max(0.08, width * pct / 100.0)), Inches(height))
        fg.fill.solid()
        fg.fill.fore_color.rgb = HEAT_RAMP[3]
        fg.line.fill.background()
    add_text(slide, f"{label}  {pct:.0f}%", left, top + height + 0.04, width, 0.26,
             size=10, color=MUTED)
    _mark_visual()
    return bg


def add_rating_chip(slide, text: str, level: str, left: float, top: float,
                    width=1.2, height=0.32):
    """A Low / Medium / High chip. The LABEL is always drawn: colour alone
    fails colour-blind readers and dies in a greyscale printout."""
    fills = {"low": GREEN, "medium": AMBER, "high": RED, "info": HEAT_RAMP[2]}
    box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
    box.fill.solid()
    box.fill.fore_color.rgb = fills.get(str(level).lower(), MUTED)
    box.line.fill.background()
    tf = box.text_frame
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = str(text)
    r.font.size = Pt(10)
    r.font.bold = True
    r.font.color.rgb = WHITE
    return box


def add_timeline(slide, events: Sequence[tuple[str, str]], left=CONTENT_LEFT,
                 top=CONTENT_TOP + 1.0, width=CONTENT_W - 0.6):
    """events = [(date_label, text), ...] along one line.

    Worth it for several dated milestones, such as end-of-support dates. For
    one or two dates, a sentence is clearer than a drawing.
    """
    events = list(events)[:6]
    if not events:
        return None
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                  Inches(width), Inches(0.04))
    line.fill.solid()
    line.fill.fore_color.rgb = HEAT_RAMP[1]
    line.line.fill.background()
    step = width / max(1, len(events) - 1) if len(events) > 1 else 0
    for i, (date_label, text) in enumerate(events):
        x = left + i * step if len(events) > 1 else left + width / 2
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x - 0.07), Inches(top - 0.05),
                                     Inches(0.16), Inches(0.16))
        dot.fill.solid()
        dot.fill.fore_color.rgb = HEAT_RAMP[3]
        dot.line.fill.background()
        box_w = min(2.2, width / len(events))
        # Clamp inside the content area: the first and last markers would
        # otherwise centre their labels off the edge of the slide.
        bx = min(max(x - box_w / 2, CONTENT_LEFT), CONTENT_RIGHT - box_w)
        add_text(slide, str(date_label), bx, top - 0.55, box_w, 0.3,
                 size=11, bold=True, color=INK, align=PP_ALIGN.CENTER)
        add_text(slide, str(text), bx, top + 0.2, box_w, 0.8,
                 size=10, color=MUTED, align=PP_ALIGN.CENTER)
    _mark_visual()
    return line


# ---- composite blocks ---------------------------------------------------------
def add_kpi_row(slide, items: Sequence[tuple[str, str]], top=CONTENT_TOP,
                left=CONTENT_LEFT, width: float | None = None, height=1.1):
    """items = [(label, value), ...] -> tiles. Value is a pre-formatted string.

    Default width follows main_width(): full content when the Insights rail is
    free, main column once it is claimed. Pass an explicit width to override.
    """
    if width is None:
        width = main_width()
    items = [(str(lab), str(val)) for lab, val in list(items)[:6]]
    before = _shape_ids(slide)
    n = max(len(items), 1)
    gap = 0.2
    w = (width - gap * (n - 1)) / n
    for i, (label, value) in enumerate(items):
        x = left + i * (w + gap)
        box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(top),
                                     Inches(w), Inches(height))
        box.fill.solid()
        box.fill.fore_color.rgb = NAVY
        box.line.fill.background()
        add_text(slide, str(label).upper(), x + 0.15, top + 0.08, w - 0.3, 0.3,
                 size=10, color=WHITE)
        _, vsize = shrink_to_fit(str(value), w - 0.3, 24, floor=12)
        add_text(slide, value, x + 0.15, top + 0.4, w - 0.3, 0.6,
                 size=vsize, bold=True, color=ORANGE, fit=False)
    _register_block(
        "kpi_row",
        sorted(_shape_ids(slide) - before),
        items=items,
        top=top,
        left=left,
        width=width,
        height=height,
    )
    _mark_visual()


def add_insights_box(slide, bullets: Sequence[str], left=INSIGHTS_LEFT, top=CONTENT_TOP,
                     width=INSIGHTS_W, height: float | None = None):
    """Claim the right-hand Insights rail and reflow prior content out of it."""
    if height is None:
        height = max(1.0, FOOTER_Y - top - 0.05)
    # Reflow registered blocks (and clamp anything else) before placing the rail.
    _reflow_blocks_for_insights(slide)
    before = _shape_ids(slide)
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
    box.fill.solid()
    box.fill.fore_color.rgb = NAVY
    box.line.fill.background()
    add_text(slide, "Insights", left + 0.2, top + 0.15, width - 0.4, 0.4,
             size=16, bold=True, color=ORANGE)
    add_bullets(slide, [str(b) for b in bullets][:6], left + 0.2, top + 0.65,
                width - 0.4, height - 0.85, size=12, color=WHITE)
    _meta()["insights"] = True
    # Do not let the clamp pass touch the rail we just drew.
    _clamp_shapes_out_of_insights(slide, exclude_ids=_shape_ids(slide) - before)


def add_insufficient_data(slide, source: str, reason: str, how_to_enable: str = "",
                          left=CONTENT_LEFT, top=CONTENT_TOP + 0.1, width=CONTENT_W,
                          height=3.2):
    """The standard 'we could not collect this' panel. NEVER invent numbers."""
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
    box.fill.solid()
    box.fill.fore_color.rgb = PANEL
    box.line.color.rgb = AMBER
    add_text(slide, "Insufficient data", left + 0.3, top + 0.2, width - 0.6, 0.5,
             size=22, bold=True, color=AMBER)
    add_text(slide, f"Source: {source}", left + 0.3, top + 0.8, width - 0.6, 0.4,
             size=14, bold=True, color=INK)
    add_text(slide, reason, left + 0.3, top + 1.25, width - 0.6, 0.9, size=14, color=INK)
    if how_to_enable:
        add_text(slide, f"To include this section: {how_to_enable}", left + 0.3,
                 top + 2.2, width - 0.6, 0.8, size=12, color=MUTED)


# ---- slide recipes (one call = one finished slide) ----------------------------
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
                              kind="bar", stacked=False, source: str = "", period: str = "",
                              notes: Sequence[str] | None = None):
    s = new_slide("Title Only_1")
    set_title(s, title)
    if not categories or not series:
        add_insufficient_data(s, title, "No data points were returned for this period.")
        return s
    if kind == "line":
        add_line_chart(s, categories, series)
    elif kind in ("pie", "doughnut"):
        vals = list(series.values())[0]
        add_pie_chart(s, categories, vals, doughnut=(kind == "doughnut"))
    else:
        add_bar_chart(s, categories, series, stacked=stacked)
    add_insights_box(s, insights)
    if source:
        add_source_footer(s, source, period)
    if notes:
        set_notes(s, notes)
    return s


def slide_kpi_with_insights(title, items: Sequence[tuple[str, str]],
                            insights: Sequence[str], source: str = "", period: str = "",
                            notes: Sequence[str] | None = None):
    """KPI row + Insights rail. Safe in either internal order; prefer this over
    calling add_kpi_row / add_insights_box separately."""
    s = new_slide("Title Only_1")
    set_title(s, title)
    if not items:
        add_insufficient_data(s, title, "No headline figures were available for this period.")
        return s
    add_kpi_row(s, items)
    add_insights_box(s, insights)
    if source:
        add_source_footer(s, source, period)
    if notes:
        set_notes(s, notes)
    return s


def slide_table(title, headers, rows, note: str = "", source: str = "", period: str = "",
                notes: Sequence[str] | None = None):
    """One table on one slide. Prefer slide_table_paged for anything that might
    be long: this recipe pages automatically if the rows do not fit."""
    rows = [list(r) for r in rows]
    if not rows:
        s = new_slide("Title Only_1")
        set_title(s, title)
        add_insufficient_data(s, title, "No rows were returned for this period.")
        return s
    cap = rows_per_slide()
    if len(rows) > cap:
        return slide_table_paged(title, headers, rows, note=note, source=source,
                                 period=period, notes=notes)[0]
    s = new_slide("Title Only_1")
    set_title(s, title)
    add_table(s, headers, rows)
    if note:
        add_text(s, note, CONTENT_LEFT, FOOTER_Y - 0.3, CONTENT_W, 0.3, size=10, color=MUTED)
    if source:
        add_source_footer(s, source, period)
    if notes:
        set_notes(s, notes)
    return s


def slide_table_paged(title, headers, rows, note: str = "", source: str = "",
                      period: str = "", notes: Sequence[str] | None = None,
                      max_pages: int = 6):
    """Split a long table across slides, titled '(1 of N)'.

    Rows are NEVER dropped silently. If the data exceeds max_pages, the last
    slide states exactly how many rows were omitted, so the reader knows the
    table is partial and can ask for the full export.
    """
    rows = [list(r) for r in rows]
    if not rows:
        return [slide_table(title, headers, rows, note=note, source=source, period=period)]
    cap = rows_per_slide()
    pages = [rows[i:i + cap] for i in range(0, len(rows), cap)]
    omitted = 0
    if len(pages) > max_pages:
        omitted = sum(len(p) for p in pages[max_pages:])
        pages = pages[:max_pages]
    out = []
    for i, page in enumerate(pages, start=1):
        label = f"{title} ({i} of {len(pages)})" if len(pages) > 1 else str(title)
        s = new_slide("Title Only_1")
        set_title(s, label)
        add_table(s, headers, page)
        tail = note
        if i == len(pages) and omitted:
            msg = f"{omitted} further rows are not shown. Ask for the full export."
            tail = f"{note}  {msg}".strip()
            _LOG.append(f"'{title}': {omitted} rows omitted after {max_pages} pages")
        if tail:
            add_text(s, tail, CONTENT_LEFT, FOOTER_Y - 0.3, CONTENT_W, 0.3,
                     size=10, color=MUTED)
        if source:
            add_source_footer(s, source, period)
        if notes and i == 1:
            set_notes(s, notes)
        out.append(s)
    return out


def slide_heatmap(title, row_labels, col_labels, levels, legend=None, source: str = "",
                  period: str = "", notes: Sequence[str] | None = None):
    s = new_slide("Title Only_1")
    set_title(s, title)
    if not row_labels or not col_labels:
        add_insufficient_data(s, title, "No coverage information was produced for this run.")
        return s
    # Drop the grid a little when a legend is shown, so the legend line never
    # lands on a title that wrapped to two lines.
    add_heatmap(s, row_labels, col_labels, levels, legend=legend,
                top=CONTENT_TOP + (0.38 if legend else 0.0))
    if source:
        add_source_footer(s, source, period)
    if notes:
        set_notes(s, notes)
    return s


def slide_insufficient(title: str, source: str, reason: str, how_to_enable: str = ""):
    s = new_slide("Title Only_1")
    set_title(s, title)
    add_insufficient_data(s, source, reason, how_to_enable)
    return s


# ---- QA -----------------------------------------------------------------------
def prune_empty_placeholders() -> int:
    n = 0
    for slide in _prs().slides:
        for sh in list(slide.placeholders):
            if sh.has_text_frame and not sh.text_frame.text.strip():
                sh._element.getparent().remove(sh._element)
                n += 1
    return n


def check_deck() -> str:
    """The gate. Returns JSON: issues, warnings and the visual ratio.

    This exists because the model cannot see a rendered slide. Everything a
    human reviewer would catch by looking has to be caught here instead.
    """
    prs = _prs()
    W, H = prs.slide_width, prs.slide_height
    right_limit = Inches(CONTENT_RIGHT + 0.2)
    bottom_limit = Inches(FOOTER_Y + 0.35)
    issues: list[str] = []
    warnings: list[str] = []
    visual_slides = 0

    for i, slide in enumerate(prs.slides, start=1):
        meta = _META[i - 1] if i - 1 < len(_META) else {}
        if meta.get("visuals", 0) > 0:
            visual_slides += 1
        if meta.get("visuals", 0) > 2:
            warnings.append(f"slide {i}: {meta['visuals']} visuals (limit 2)")
        if meta.get("truncated", 0):
            warnings.append(f"slide {i}: {meta['truncated']} text item(s) truncated")
        if meta.get("title_len", 0) > TITLE_MAX_CHARS:
            warnings.append(
                f"slide {i}: title is {meta['title_len']} chars, over {TITLE_MAX_CHARS}")

        checked: list[tuple[str, tuple[int, int, int, int]]] = []
        for sh in slide.shapes:
            if sh.left is None or sh.width is None or sh.top is None or sh.height is None:
                continue
            if sh.left < 0 or sh.top < 0 or sh.left + sh.width > W or sh.top + sh.height > H:
                issues.append(f"slide {i}: '{sh.name}' extends beyond the slide")
                continue
            # Placeholders come from the template's own layouts. We do not
            # control their geometry, so flagging them is noise.
            if sh.is_placeholder:
                continue
            if sh.left + sh.width > right_limit:
                warnings.append(f"slide {i}: '{sh.name}' runs under the right-hand bar")
            elif sh.top + sh.height > bottom_limit:
                warnings.append(f"slide {i}: '{sh.name}' crosses the footer rule")
            if sh.has_text_frame:
                if len(sh.text_frame.text) > 700:
                    warnings.append(
                        f"slide {i}: '{sh.name}' holds {len(sh.text_frame.text)} chars")
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size is not None and r.font.size < Pt(MIN_FONT_PT):
                            issues.append(
                                f"slide {i}: '{sh.name}' uses {r.font.size.pt:g}pt, "
                                f"below the {MIN_FONT_PT}pt floor")
            box = _emu_box(sh)
            if box is not None:
                checked.append((sh.name, box))

        # Pairwise overlap: the model cannot see collisions, so this is the gate.
        # Nested labels inside tiles/panels are ignored; partial crossings are not.
        for a_idx in range(len(checked)):
            for b_idx in range(a_idx + 1, len(checked)):
                a_name, a_box = checked[a_idx]
                b_name, b_box = checked[b_idx]
                area = _overlap_area_sqin(a_box, b_box)
                if _nested_or_edge(a_box, b_box, area):
                    continue
                issues.append(
                    f"slide {i}: '{a_name}' overlaps '{b_name}' "
                    f"({area:.2f} in²)")

    total = len(prs.slides)
    ratio = round(visual_slides / total, 2) if total else 0.0
    # A12 / §14.3: target 40%–60% of slides carrying a visual.
    if total >= 10 and not (0.40 <= ratio <= 0.60):
        warnings.append(
            f"visual ratio {ratio:.0%} is outside 40-60%: "
            f"{'too few visuals' if ratio < 0.40 else 'too many visuals'}")

    if _COUNTS.get("truncations"):
        warnings.append(
            f"{_COUNTS['truncations']} text item(s) shortened to fit; "
            f"the tightest was {_COUNTS['shortest']} characters")

    return json.dumps({
        "slides": total,
        "visual_slides": visual_slides,
        "visual_ratio": ratio,
        "issues": issues,          # must be empty before the deck is accepted
        "warnings": warnings,      # acceptable, but reported in the job events
        "notes": _LOG,
    }, indent=1)
