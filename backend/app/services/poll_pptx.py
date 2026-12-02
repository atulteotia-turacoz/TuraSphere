"""Build a PowerPoint deck for a live poll (Slido-style).

Slide 1 tells the audience how to join (URL, 6-digit code, QR). Then one slide per
question: the question, its options, the join strip, and a "Show live results"
button. In slideshow, clicking that button opens the presenter screen on that
question, which also activates it, so every phone on the poll switches to it.
"""
import io
from urllib.parse import urlparse

import segno
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu

PRIMARY = RGBColor(0x3E, 0xA1, 0x51)
PRIMARY_DARK = RGBColor(0x16, 0x34, 0x1F)
INK = RGBColor(0x11, 0x18, 0x27)
MUTED = RGBColor(0x6B, 0x72, 0x80)
LIGHT = RGBColor(0xF3, 0xF4, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def qr_png(data: str, scale: int = 10) -> bytes:
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="png", scale=scale, border=2, dark="#111827")
    return buf.getvalue()


def _text(slide, x, y, w, h, text, size, color=INK, bold=False, align=PP_ALIGN.LEFT,
          anchor=MSO_ANCHOR.TOP, font="Calibri"):
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font
    return box


def _rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE, line=None):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    return s


def _fill_bg(slide, color):
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = color


def _notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def _join_strip(slide, host_join, code, qr):
    """Top bar shown on every question slide: where to join + small QR."""
    _rect(slide, 0, 0, SLIDE_W, Inches(0.95), PRIMARY)
    _text(slide, Inches(0.5), Inches(0.12), Inches(9), Inches(0.75),
          f"Join at {host_join}", 20, WHITE, anchor=MSO_ANCHOR.MIDDLE)
    _text(slide, Inches(8.2), Inches(0.12), Inches(3.6), Inches(0.75),
          f"#{code}", 30, WHITE, bold=True, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    slide.shapes.add_picture(io.BytesIO(qr), Inches(12.0), Inches(0.08), Inches(0.8), Inches(0.8))


def _live_button(slide, url, label="▶  Show live results"):
    btn = _rect(slide, Inches(9.6), Inches(6.55), Inches(3.3), Inches(0.62), PRIMARY,
                shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tf = btn.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.size = Pt(16)
    r.font.bold = True
    r.font.color.rgb = WHITE
    btn.click_action.hyperlink.address = url
    return btn


def _option_text(o, i):
    if isinstance(o, str):
        return o
    return (o or {}).get("text") or f"Option {chr(65 + i)}"


def build_poll_pptx(poll_title: str, questions: list, join_code: str,
                    base_url: str, present_token: str) -> bytes:
    base = base_url.rstrip("/")
    join_url = f"{base}/join/{join_code}"
    host = urlparse(base).netloc or base
    host_join = f"{host}/join"
    qr_big = qr_png(join_url, scale=12)
    qr_small = qr_png(join_url, scale=6)

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank = prs.slide_layouts[6]

    # ── Slide 1: how to join ──
    s = prs.slides.add_slide(blank)
    _fill_bg(s, PRIMARY_DARK)
    _text(s, Inches(0.8), Inches(0.9), Inches(7.6), Inches(1.6), poll_title, 40, WHITE, bold=True)
    _text(s, Inches(0.8), Inches(2.9), Inches(7.6), Inches(0.6), "Join at", 22, RGBColor(0xC9, 0xE6, 0xC4))
    _text(s, Inches(0.8), Inches(3.4), Inches(7.6), Inches(0.9), host_join, 34, WHITE, bold=True)
    _text(s, Inches(0.8), Inches(4.5), Inches(7.6), Inches(0.6), "and enter code", 22, RGBColor(0xC9, 0xE6, 0xC4))
    _text(s, Inches(0.8), Inches(5.0), Inches(7.6), Inches(1.2), f"#{join_code}", 60, WHITE, bold=True)
    card = _rect(s, Inches(8.9), Inches(1.4), Inches(3.8), Inches(4.4), WHITE, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    card.adjustments[0] = 0.06
    s.shapes.add_picture(io.BytesIO(qr_big), Inches(9.2), Inches(1.6), Inches(3.2), Inches(3.2))
    _text(s, Inches(8.9), Inches(4.95), Inches(3.8), Inches(0.6), "Scan to join", 18, INK,
          bold=True, align=PP_ALIGN.CENTER)
    _live_button(s, f"{base}/present/{present_token}", "▶  Open live screen")
    _notes(s, f"Audience joins at {join_url} (or scans the QR).\n"
              f"Presenter screen: {base}/present/{present_token}")

    # ── One slide per question ──
    for qi, q in enumerate(questions or []):
        s = prs.slides.add_slide(blank)
        _fill_bg(s, WHITE)
        _join_strip(s, host_join, join_code, qr_small)

        _text(s, Inches(0.6), Inches(1.2), Inches(2), Inches(0.4),
              f"QUESTION {qi + 1} OF {len(questions)}", 12, PRIMARY, bold=True)
        title_box = _text(s, Inches(0.6), Inches(1.55), Inches(12.1), Inches(1.2),
                          q.get("title") or f"Question {qi + 1}", 32, INK, bold=True)
        title_box.text_frame.auto_size = None

        is_text = q.get("type") == "text"
        opts = [] if is_text else (q.get("options") or [])
        top = Inches(2.95)
        bottom = Inches(6.35)
        if is_text:
            box = _rect(s, Inches(0.6), top, Inches(12.1), Inches(1.4), LIGHT,
                        shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            box.adjustments[0] = 0.08
            _text(s, Inches(0.9), top, Inches(11.5), Inches(1.4),
                  "Open question — type your answer on your phone", 22, MUTED,
                  anchor=MSO_ANCHOR.MIDDLE)
        elif opts:
            n = len(opts)
            two_cols = n > 5
            rows = (n + 1) // 2 if two_cols else n
            gap = Inches(0.14)
            row_h = min(Inches(0.72), Emu(int((bottom - top - gap * (rows - 1)) / rows)))
            col_w = Inches(5.95) if two_cols else Inches(12.1)
            for oi, o in enumerate(opts):
                col, row = (oi // rows, oi % rows) if two_cols else (0, oi)
                x = Inches(0.6) + col * (col_w + Inches(0.2))
                y = top + row * (row_h + gap)
                pill = _rect(s, x, y, col_w, row_h, LIGHT, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
                pill.adjustments[0] = 0.18
                badge = _rect(s, x + Inches(0.12), y + Emu(int(row_h * 0.15)), Emu(int(row_h * 0.7)),
                              Emu(int(row_h * 0.7)), PRIMARY, shape=MSO_SHAPE.OVAL)
                btf = badge.text_frame
                btf.margin_left = btf.margin_right = btf.margin_top = btf.margin_bottom = 0
                btf.vertical_anchor = MSO_ANCHOR.MIDDLE
                bp = btf.paragraphs[0]
                bp.alignment = PP_ALIGN.CENTER
                br = bp.add_run()
                br.text = chr(65 + oi)
                br.font.size = Pt(14)
                br.font.bold = True
                br.font.color.rgb = WHITE
                _text(s, x + Inches(0.3) + Emu(int(row_h * 0.7)), y, col_w - Inches(1.0), row_h,
                      _option_text(o, oi), 20 if n <= 5 else 16, INK, anchor=MSO_ANCHOR.MIDDLE)
            if q.get("allow_multiple"):
                _text(s, Inches(0.6), Inches(6.62), Inches(6), Inches(0.45),
                      "Multiple answers allowed", 13, MUTED)

        _live_button(s, f"{base}/present/{present_token}?q={qi}")
        _notes(s, "Click “Show live results” during the slideshow: it opens the live screen on this "
                  "question and switches every participant's phone to it.\n"
                  f"Direct link: {base}/present/{present_token}?q={qi}")

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
