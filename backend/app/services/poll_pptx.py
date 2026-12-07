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


def _add_question_slide(prs, q, qi, total, host_join, join_code, qr_small, base, present_token,
                        live_button=True):
    """One question slide: join strip, the question and its options (and a live button)."""
    blank = prs.slide_layouts[6]
    s = prs.slides.add_slide(blank)
    _fill_bg(s, WHITE)
    _join_strip(s, host_join, join_code, qr_small)

    _text(s, Inches(0.6), Inches(1.2), Inches(2), Inches(0.4),
          f"QUESTION {qi + 1} OF {total}", 12, PRIMARY, bold=True)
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

    if live_button:
        _live_button(s, f"{base}/present/{present_token}?q={qi}")
    _notes(s, "Click “Show live results” during the slideshow: it opens the live screen on this "
              "question and switches every participant's phone to it.\n"
              f"Direct link: {base}/present/{present_token}?q={qi}")
    return s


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
        _add_question_slide(prs, q, qi, len(questions), host_join, join_code, qr_small, base, present_token)

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


# ── One slide for the PowerPoint task pane (Slido-style "Insert") ──────────────
# The slide carries the question as normal shapes (so it still reads fine without the
# add-in) and, on top, the TuraQuant Live Poll content add-in already set to this poll
# and question. The task pane inserts it with PowerPoint.insertSlidesFromBase64.
WEBEXT_NS = "http://schemas.microsoft.com/office/webextensions/webextension/2010/11"
RT_WEBEXT = "http://schemas.microsoft.com/office/2011/relationships/webextension"
CT_WEBEXT = "application/vnd.ms-office.webextension+xml"
# 1x1 transparent PNG: the add-in's offline snapshot, so the slide's own shapes show through.
_BLANK_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def _webext_xml(addin_id: str, props: dict, snap_rid: str) -> bytes:
    import json
    from uuid import uuid4
    from xml.sax.saxutils import quoteattr

    # Sideloaded (Windows registry / Mac wef folder) first; admin-deployed as fallback.
    refs = [("developer", "Registry"), ("EXCatalog", "EXCatalog"), ("developer", "FileSystem")]
    ref = lambda st, t: f'<we:reference id="{addin_id}" version="1.0.0.0" store="{st}" storeType="{t}"/>'
    prop_xml = "".join(f"<we:property name={quoteattr(k)} value={quoteattr(json.dumps(v))}/>"
                       for k, v in props.items())
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<we:webextension xmlns:we="{WEBEXT_NS}" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        f'id="{{{str(uuid4()).upper()}}}">'
        + ref(*refs[0])
        + "<we:alternateReferences>" + "".join(ref(*r) for r in refs[1:]) + "</we:alternateReferences>"
        + f"<we:properties>{prop_xml}</we:properties>"
        + "<we:bindings/>"
        + f'<we:snapshot r:embed="{snap_rid}"/>'
        + "</we:webextension>"
    ).encode("utf-8")


_FONT_DIR = __import__("pathlib").Path(__file__).resolve().parents[2] / "fonts"


def _font(size, bold=False):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(_FONT_DIR / ("Aptos-Bold.ttf" if bold else "Aptos.ttf")), size)
    except OSError:
        return ImageFont.load_default(size=size)


def _wrap(draw, text, font, width, max_lines):
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".") + "…"
    return lines


def addin_snapshot_png(question: dict, qi: int, total: int, join_code: str, host_join: str, qr: bytes) -> bytes:
    """Preview of the live slide (what the add-in draws, with no votes yet). PowerPoint
    shows it in the thumbnail and until the add-in has loaded, instead of a blank box."""
    from PIL import Image, ImageDraw

    W, H = 1600, 900
    img = Image.new("RGB", (W, H), (248, 250, 252))
    d = ImageDraw.Draw(img)
    green, ink, muted, track = (62, 161, 81), (15, 23, 42), (100, 116, 139), (226, 239, 222)
    d.rectangle([0, 0, W, 130], fill=green)
    d.text((40, 65), f"Join at {host_join}", font=_font(34), fill="white", anchor="lm")
    code_font = _font(52, bold=True)
    d.text((W - 190, 65), f"#{join_code}", font=code_font, fill="white", anchor="rm")
    q_img = Image.open(io.BytesIO(qr)).convert("RGB").resize((104, 104), Image.NEAREST)
    d.rounded_rectangle([W - 160, 8, W - 30, 122], radius=10, fill="white")
    img.paste(q_img, (W - 147, 13))

    d.text((40, 175), f"QUESTION {qi + 1} OF {total}", font=_font(24, bold=True), fill=green)
    y = 215
    for line in _wrap(d, question.get("title") or f"Question {qi + 1}", _font(54, bold=True), W - 80, 2):
        d.text((40, y), line, font=_font(54, bold=True), fill=ink)
        y += 66
    y += 24
    if question.get("type") == "text":
        d.rounded_rectangle([40, y, W - 40, y + 150], radius=16, fill=(241, 245, 249))
        d.text((70, y + 75), "Open question — answer on your phone", font=_font(32), fill=muted, anchor="lm")
    else:
        opts = question.get("options") or []
        step = min(92, max(48, (H - y - 70) // max(1, len(opts))))
        f = _font(32 if step >= 80 else 24)
        for oi, o in enumerate(opts[:10]):
            d.text((40, y), chr(65 + oi), font=f, fill=muted)
            d.text((80, y), _option_text(o, oi)[:90], font=f, fill=ink)
            d.text((W - 40, y), "0%", font=_font(30, bold=True), fill=ink, anchor="ra")
            d.rounded_rectangle([40, y + step * 0.48, W - 40, y + step * 0.48 + 14], radius=7, fill=track)
            y += step
    d.line([0, H - 70, W, H - 70], fill=(226, 232, 240), width=2)
    d.text((40, H - 35), "0 voted", font=_font(26), fill=muted, anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _embed_content_addin(slide, addin_id: str, props: dict, x, y, w, h, snapshot: bytes = None):
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI

    package = slide.part.package
    n = sum(1 for p in package.iter_parts() if str(p.partname).startswith("/ppt/webextensions/")) + 1
    snap = Part(PackURI(f"/ppt/media/tq_addin_snapshot{n}.png"), "image/png", package, snapshot or _BLANK_PNG)
    we_part = Part(PackURI(f"/ppt/webextensions/webextension{n}.xml"), CT_WEBEXT, package, b"")
    snap_rid = we_part.relate_to(snap, RT.IMAGE)
    we_part._blob = _webext_xml(addin_id, props, snap_rid)
    we_rid = slide.part.relate_to(we_part, RT_WEBEXT)
    pic_rid = slide.part.relate_to(snap, RT.IMAGE)

    sp_tree = slide.shapes._spTree
    shape_id = max([int(i) for i in sp_tree.xpath("//p:cNvPr/@id")] + [1]) + 1
    xfrm = f'<a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/>'
    xml = f"""
<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
  xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
 <mc:Choice xmlns:we="{WEBEXT_NS}" Requires="we">
  <p:graphicFrame>
   <p:nvGraphicFramePr>
    <p:cNvPr id="{shape_id}" name="TuraQuant Live Poll" title="TuraQuant Live Poll"/>
    <p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr>
    <p:nvPr/>
   </p:nvGraphicFramePr>
   <p:xfrm>{xfrm}</p:xfrm>
   <a:graphic><a:graphicData uri="{WEBEXT_NS}"><we:webextensionref r:id="{we_rid}"/></a:graphicData></a:graphic>
  </p:graphicFrame>
 </mc:Choice>
 <mc:Fallback>
  <p:pic>
   <p:nvPicPr><p:cNvPr id="{shape_id}" name="TuraQuant Live Poll"/><p:cNvPicPr><a:picLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>
   <p:blipFill><a:blip r:embed="{pic_rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
   <p:spPr><a:xfrm>{xfrm}</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
  </p:pic>
 </mc:Fallback>
</mc:AlternateContent>"""
    sp_tree.append(etree.fromstring(xml))


def build_addin_slide_pptx(questions: list, question_index, join_code: str, base_url: str,
                           present_token: str, addin_id: str, settings_keys=("tqPresentKey", "tqQuestion")) -> bytes:
    """A one-slide deck for the task pane to insert. `question_index` None means the
    add-in follows whichever question is live."""
    base = base_url.rstrip("/")
    host = urlparse(base).netloc or base
    qr_small = qr_png(f"{base}/join/{join_code}", scale=6)

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    qi = question_index if question_index is not None else 0
    q = (questions or [{}])[qi] if questions else {"title": "Live poll"}
    s = _add_question_slide(prs, q, qi, len(questions or [1]), f"{host}/join", join_code, qr_small,
                            base, present_token, live_button=False)
    key_name, q_name = settings_keys
    # Whole slide: the add-in draws its own join bar. The slide's own shapes stay
    # underneath, so the slide still reads fine wherever the add-in can't load.
    try:
        snapshot = addin_snapshot_png(q, qi, len(questions or [1]), join_code, f"{host}/join", qr_small)
    except Exception:  # a preview is nice to have; never block the insert
        snapshot = None
    _embed_content_addin(s, addin_id, {key_name: present_token, q_name: question_index},
                         0, 0, SLIDE_W, SLIDE_H, snapshot)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
