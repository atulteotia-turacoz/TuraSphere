"""PDF report of one KOL assessment, in a plain, sober house style.

Built server-side with reportlab so the browser downloads a real PDF file. The
page used to open the browser's print dialog on an HTML page whose colours were
CSS variables that only exist inside the app, so the "PDF" came out grey.

Style: white page, the TuraSphere logo in the header, dark-grey text, light-grey
rules and fills. Colour is kept for meaning only: the approval status
(green / red / amber) and one brand-green accent.

`build_assessment_pdf(data)` takes plain dicts (see the endpoint for the shape)
and returns PDF bytes.
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)

LOGO_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "turasphere-logo.png")

# Palette: neutrals from the web app's light theme, plus brand green and the
# three status colours.
ACCENT = colors.HexColor("#2C7139")       # brand green (dark)
ACCENT_SOFT = colors.HexColor("#3EA151")
SUCCESS = colors.HexColor("#2C7139")
WARNING = colors.HexColor("#A86600")
DANGER = colors.HexColor("#B3261E")
TEXT = colors.HexColor("#1F1F1D")
TEXT_2 = colors.HexColor("#5C5F58")
TEXT_3 = colors.HexColor("#8E918A")
BORDER = colors.HexColor("#E2E2DC")
FILL = colors.HexColor("#F6F6F3")         # light panels
FILL_2 = colors.HexColor("#EDEDE8")       # table header / category rows
TRACK = colors.HexColor("#E6E6E1")
WHITE = colors.white

SOURCE_LABELS = {
    "cv": "CV",
    "pubmed": "PubMed",
    "google_scholar": "Google Scholar",
    "researchgate": "ResearchGate",
    "scopus": "Scopus",
    "manual": "Reviewer",
    "rules": "Rules",
}

PAGE_W, PAGE_H = A4
MARGIN = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
HEADER_H = 24 * mm


def _p(text) -> str:
    """Escape for a reportlab Paragraph (which reads a small XML dialect)."""
    return escape(str(text or "")).replace("\n", "<br/>")


def _num(v) -> str:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    return f"{f:.1f}".rstrip("0").rstrip(".") if f != int(f) else str(int(f))


def _tier_label(tier) -> str:
    if not tier:
        return "N/A"
    return str(tier).replace("_", " ").title().replace("Kol", "KOL")


def _parse_dt(value):
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", ""))
        except ValueError:
            return None
    return value


def _fmt_dt(value) -> str:
    d = _parse_dt(value)
    return d.strftime("%d %b %Y, %H:%M UTC") if d else (value or "")


def _fmt_date(value) -> str:
    d = _parse_dt(value)
    return d.strftime("%d %b %Y") if d else (value or "-")


# ── Styles ──────────────────────────────────────────────────────────────────
S = {
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, leading=14,
                         textColor=TEXT, spaceBefore=2, spaceAfter=6),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.3, leading=13.5, textColor=TEXT),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10.5, textColor=TEXT_2),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.2, leading=10.6, textColor=TEXT),
    "cell_b": ParagraphStyle("cell_b", fontName="Helvetica-Bold", fontSize=8.4, leading=10.8, textColor=TEXT),
    "cell_code": ParagraphStyle("cell_code", fontName="Helvetica", fontSize=7, leading=9, textColor=TEXT_3),
    "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.6, leading=10, textColor=TEXT_2),
    "th_r": ParagraphStyle("th_r", fontName="Helvetica-Bold", fontSize=7.6, leading=10, textColor=TEXT_2,
                           alignment=TA_RIGHT),
    "cat": ParagraphStyle("cat", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5, textColor=TEXT),
    "cat_r": ParagraphStyle("cat_r", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5, textColor=TEXT,
                            alignment=TA_RIGHT),
    "codes": ParagraphStyle("codes", fontName="Helvetica", fontSize=8.5, leading=11, textColor=TEXT_2,
                            spaceAfter=3),
    "name": ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=TEXT),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=9.2, leading=12.5, textColor=TEXT_2),
    "kpi_l": ParagraphStyle("kpi_l", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=TEXT_3),
    "kpi_v": ParagraphStyle("kpi_v", fontName="Helvetica-Bold", fontSize=14, leading=17, textColor=TEXT),
    "kpi_s": ParagraphStyle("kpi_s", fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=TEXT_3),
    "status_l": ParagraphStyle("status_l", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=TEXT_3),
    "status_s": ParagraphStyle("status_s", fontName="Helvetica", fontSize=8, leading=10.5, textColor=TEXT_2),
    "reason_l": ParagraphStyle("reason_l", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=DANGER),
    "reason": ParagraphStyle("reason", fontName="Helvetica", fontSize=9.3, leading=13.5, textColor=TEXT),
}


# ── Custom drawings ─────────────────────────────────────────────────────────
class ScoreRing(Flowable):
    """Thin donut showing the final score out of the maximum."""

    def __init__(self, score, maximum, size=21 * mm):
        super().__init__()
        self.score, self.maximum, self.size = score or 0, maximum or 0, size
        self.width = self.height = size

    def draw(self):
        c, s = self.canv, self.size
        cx = cy = s / 2
        ring = 2.2 * mm
        rr = s / 2 - 2 - ring / 2
        frac = max(0.0, min(1.0, (self.score / self.maximum) if self.maximum else 0))
        c.setLineWidth(ring)
        c.setStrokeColor(TRACK)
        c.circle(cx, cy, rr, stroke=1, fill=0)
        if frac > 0:
            c.setStrokeColor(ACCENT)
            c.setLineCap(1)
            p = c.beginPath()
            p.arc(cx - rr, cy - rr, cx + rr, cy + rr, startAng=90, extent=-360 * frac)
            c.drawPath(p, stroke=1, fill=0)
        c.setFillColor(TEXT)
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(cx, cy, _num(self.score))
        c.setFillColor(TEXT_3)
        c.setFont("Helvetica", 6.5)
        c.drawCentredString(cx, cy - 8.5, f"of {_num(self.maximum)}")


class Bar(Flowable):
    """A thin progress bar."""

    def __init__(self, frac, width, height=1.6 * mm, color=ACCENT_SOFT):
        super().__init__()
        self.frac = max(0.0, min(1.0, frac or 0))
        self.color, self.width, self.height = color, width, height

    def draw(self):
        c, w, h = self.canv, self.width, self.height
        c.setFillColor(TRACK)
        c.roundRect(0, 0, w, h, h / 2, stroke=0, fill=1)
        if self.frac > 0:
            c.setFillColor(self.color)
            c.roundRect(0, 0, max(h, w * self.frac), h, h / 2, stroke=0, fill=1)


# ── Page decoration ─────────────────────────────────────────────────────────
def _watermark(c, doc):
    """Brand name, faint grey and diagonal. Drawn after the page content
    (onPageEnd) and translucent, so table fills cannot hide it and the text
    stays readable through it."""
    c.saveState()
    c.translate(PAGE_W / 2, PAGE_H / 2 - 10 * mm)
    c.rotate(35)
    c.setFillColor(TEXT)
    c.setFillAlpha(0.035)
    c.setFont("Helvetica-Bold", 92)
    c.drawCentredString(0, -30, "TuraSphere")
    c.restoreState()


def _decorate(generated_at: str):
    logo = ImageReader(LOGO_PATH) if os.path.exists(LOGO_PATH) else None

    def draw(c, doc):
        c.saveState()
        top = PAGE_H - 9 * mm
        # Logo, left. Its height sets the header's visual weight.
        if logo:
            iw, ih = logo.getSize()
            h = 7.5 * mm
            w = h * iw / ih
            c.drawImage(logo, MARGIN, top - h, width=w, height=h, mask="auto")
        else:
            c.setFillColor(TEXT)
            c.setFont("Helvetica-Bold", 16)
            c.drawString(MARGIN, top - 6 * mm, "turasphere")

        c.setFillColor(TEXT)
        c.setFont("Helvetica-Bold", 10)
        c.drawRightString(PAGE_W - MARGIN, top - 3 * mm, "KOL Assessment Report")
        c.setFillColor(TEXT_3)
        c.setFont("Helvetica", 7.5)
        c.drawRightString(PAGE_W - MARGIN, top - 7.3 * mm, f"Confidential  |  Generated {generated_at}")

        # Rule under the header: grey, with a short brand-green lead.
        y = PAGE_H - HEADER_H + 4 * mm
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.8)
        c.line(MARGIN, y, PAGE_W - MARGIN, y)
        c.setStrokeColor(ACCENT)
        c.setLineWidth(1.6)
        c.line(MARGIN, y, MARGIN + 28 * mm, y)

        # Footer.
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.6)
        c.line(MARGIN, 12 * mm, PAGE_W - MARGIN, 12 * mm)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(TEXT_3)
        c.drawString(MARGIN, 8 * mm, "TuraSphere  |  KOL Assessment Report")
        c.drawRightString(PAGE_W - MARGIN, 8 * mm, f"Page {doc.page}")
        c.restoreState()
    return draw


# ── Sections ────────────────────────────────────────────────────────────────
def _status(data):
    """(label, colour, subtitle) for the approval state."""
    if data.get("rejection_reason"):
        who = data.get("rejected_by_name")
        when = _fmt_dt(data.get("rejected_at"))
        sub = "Rejected" + (f" by {who}" if who else "") + (f"<br/>{when}" if when else "")
        return "REJECTED", DANGER, sub
    if data.get("approved"):
        who = data.get("approved_by_name")
        when = _fmt_dt(data.get("approved_at"))
        sub = "Approved" + (f" by {who}" if who else "") + (f"<br/>{when}" if when else "")
        return "APPROVED", SUCCESS, sub
    return "PENDING APPROVAL", WARNING, "Not yet approved or rejected"


def _identity_block(data):
    hcp = data.get("hcp") or {}
    lines = []
    codes = [(lbl, hcp.get(key)) for lbl, key in (("P-Code", "p_code"), ("Location Code", "location_code"))]
    codes = [(lbl, v) for lbl, v in codes if v]
    if codes:
        lines.append(Paragraph(
            "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                f'{lbl}: <font color="#1F1F1D"><b>{_p(v)}</b></font>' for lbl, v in codes),
            S["codes"]))
    lines.append(Paragraph(_p(hcp.get("full_name") or "HCP"), S["name"]))
    first = "  |  ".join(_p(x) for x in [hcp.get("designation"), hcp.get("specialty")] if x)
    if first:
        lines.append(Paragraph(first, S["sub"]))
    place = ", ".join(x for x in [hcp.get("institution"), hcp.get("city"), hcp.get("country")] if x)
    if place:
        lines.append(Paragraph(_p(place), S["sub"]))

    label, col, sub = _status(data)
    badge = Table(
        [[Paragraph("STATUS", S["status_l"])],
         [Paragraph(label, ParagraphStyle("st", fontName="Helvetica-Bold", fontSize=11.5, leading=14,
                                          textColor=col))],
         [Paragraph(_p(sub).replace("&lt;br/&gt;", "<br/>"), S["status_s"])]],
        colWidths=[56 * mm],
    )
    badge.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, col),
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("TOPPADDING", (0, 0), (0, 0), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
    ]))
    t = Table([[lines, badge]], colWidths=[CONTENT_W - 58 * mm, 58 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def _rejection_block(data):
    if not data.get("rejection_reason"):
        return None
    t = Table([[Paragraph("REASON FOR REJECTION", S["reason_l"])],
               [Paragraph(_p(data["rejection_reason"]), S["reason"])]],
              colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FILL),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, DANGER),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (0, 0), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
    ]))
    return t


def _kpis(data):
    score = data.get("final_score") or 0
    maximum = data.get("max_possible") or 0
    params = data.get("parameter_scores") or []
    scored = sum(1 for p in params if (p.get("score") or 0) > 0)
    pct = round(100 * score / maximum) if maximum else 0

    def card(label, value, sub):
        inner = Table([[Paragraph(label, S["kpi_l"])], [Paragraph(value, S["kpi_v"])],
                       [Paragraph(sub, S["kpi_s"])]])
        inner.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        return inner

    ring_w = 30 * mm
    card_w = (CONTENT_W - ring_w) / 3
    row = [
        ScoreRing(score, maximum),
        card("TIER", _p(_tier_label(data.get("tier"))), "KOL classification"),
        card("SCORE", f"{pct}%", f"{_num(score)} of {_num(maximum)} points"),
        card("PARAMETERS", f"{scored} / {len(params)}", "criteria with a score"),
    ]
    t = Table([row], colWidths=[ring_w, card_w, card_w, card_w], rowHeights=[25 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, -1), FILL),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("LINEBEFORE", (1, 0), (-1, 0), 0.6, BORDER),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (-1, 0), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _groups(data):
    """Parameters grouped by category, in first-seen order, with totals."""
    groups = {}
    for p in data.get("parameter_scores") or []:
        groups.setdefault(p.get("parameter_category") or "Uncategorized", []).append(p)
    totals = data.get("category_totals") or {}
    out = []
    for cat, rows in groups.items():
        capped = totals.get(cat) or {}
        cs = capped.get("score", sum((r.get("score") or 0) for r in rows))
        cm = capped.get("max", sum((r.get("max_score") or 0) for r in rows))
        out.append((cat, rows, cs, cm))
    return out


def _detail_table(groups):
    w_param, w_score, w_src = 58 * mm, 24 * mm, 22 * mm
    w_just = CONTENT_W - w_param - w_score - w_src
    data = [[Paragraph("PARAMETER", S["th"]), Paragraph("SCORE", S["th_r"]),
             Paragraph("SOURCE", S["th"]), Paragraph("JUSTIFICATION", S["th"])]]
    style = [
        ("LINEBELOW", (0, 0), (-1, 0), 1, TEXT_2),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    r = 1
    for cat, rows, cs, cm in groups:
        data.append([Paragraph(_p(cat), S["cat"]), Paragraph(f"{_num(cs)} / {_num(cm)}", S["cat_r"]), "", ""])
        style += [("SPAN", (1, r), (3, r)), ("BACKGROUND", (0, r), (-1, r), FILL_2),
                  ("VALIGN", (0, r), (-1, r), "MIDDLE")]
        r += 1
        for p in rows:
            score, mx = p.get("score") or 0, p.get("max_score") or 0
            frac = (score / mx) if mx else 0
            score_cell = [
                Paragraph(f"<b>{_num(score)}</b> / {_num(mx)}",
                          ParagraphStyle("sc", parent=S["cell"], alignment=TA_RIGHT,
                                         textColor=TEXT if score > 0 else TEXT_3)),
                Spacer(1, 2),
                Bar(frac, w_score - 12),
            ]
            name_cell = [Paragraph(_p(p.get("parameter_name")), S["cell_b"])]
            if p.get("parameter_code"):
                name_cell.append(Paragraph(_p(p["parameter_code"]), S["cell_code"]))
            src = p.get("scoring_source") or "cv"
            data.append([
                name_cell,
                score_cell,
                Paragraph(_p(SOURCE_LABELS.get(src, src.replace("_", " ").title())), S["cell"]),
                Paragraph(_p(p.get("justification") or "-"), S["cell"]),
            ])
            style.append(("LINEBELOW", (0, r), (-1, r), 0.4, BORDER))
            r += 1
    t = Table(data, colWidths=[w_param, w_score, w_src, w_just], repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def build_assessment_pdf(data: dict) -> bytes:
    buf = io.BytesIO()
    generated = datetime.utcnow().strftime("%d %b %Y, %H:%M UTC")
    hcp_name = (data.get("hcp") or {}).get("full_name") or "HCP"
    doc = BaseDocTemplate(
        buf, pagesize=A4, title=f"KOL Assessment - {hcp_name}", author="TuraSphere",
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=HEADER_H + 4 * mm, bottomMargin=18 * mm,
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=_decorate(generated),
                                       onPageEnd=_watermark)])

    groups = _groups(data)
    story = [_identity_block(data), Spacer(1, 5 * mm)]
    rej = _rejection_block(data)
    if rej:
        story += [rej, Spacer(1, 5 * mm)]
    story += [_kpis(data), Spacer(1, 2 * mm)]
    meta = [f"Assessed on <b>{_fmt_date(data.get('created_at'))}</b>"]
    if data.get("scoring_mode"):
        meta.append(f"Scoring: <b>{_p(data['scoring_mode'])}</b>")
    meta.append(f"Assessment ID: <b>{data.get('assessment_id')}</b>")
    story += [Paragraph("  |  ".join(meta), S["small"]), Spacer(1, 7 * mm)]

    if data.get("justification"):
        box = Table([[Paragraph(_p(data["justification"]), S["body"])]], colWidths=[CONTENT_W])
        box.setStyle(TableStyle([
            ("LINEBEFORE", (0, 0), (0, -1), 2, ACCENT),
            ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story += [KeepTogether([Paragraph("Assessment Summary", S["h2"]), box]), Spacer(1, 7 * mm)]
    if groups:
        # The heading never sits alone at the foot of a page.
        story += [CondPageBreak(45 * mm), Paragraph("Detailed Parameter Scores", S["h2"]), _detail_table(groups)]

    doc.build(story)
    return buf.getvalue()
