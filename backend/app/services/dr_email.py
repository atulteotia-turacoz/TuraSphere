"""Dr Communications emails: HTML emailers, polls inside an email, and tracking.

The stored copy of an email (dr_communications.body) never contains tracking: it is
shown inside the app, and opening it there must not count as the doctor opening it.
Polls are stored as buttons with dead `tq-vote:` links; `instrument()` turns those
into the doctor's own links, rewrites the other links and adds the open pixel, just
before the email leaves.
"""
import hashlib
import hmac
import html
import re
from urllib.parse import urlencode

from app.core.config import settings

POLL_TOKEN_RE = re.compile(r"\[\[poll:(\d+)\]\]")
_VOTE_HREF_RE = re.compile(r"tq-vote:(\d+)(?:/(\d+)/(\d+))?")
_HREF_RE = re.compile(r"(<a(?:rea)?\b[^>]*?\bhref\s*=\s*)([\"'])(.*?)\2", re.I | re.S)
_FULL_DOC_RE = re.compile(r"<(html|body)\b", re.I)
_HEAD_RE = re.compile(r"<head\b[^>]*>", re.I)
_BODY_END_RE = re.compile(r"</body\s*>", re.I)
# Our own links in an email: already personal, or (unsubscribe) must work directly.
_OWN_LINK_RE = re.compile(r"/public/dr-comms/(unsubscribe|poll)/")

GMAIL_CLIP_BYTES = 102 * 1024
MAX_BODY_BYTES = 2 * 1024 * 1024


# ── HTML emailer ─────────────────────────────────────────

def before_body_end(doc: str, extra: str) -> str:
    ends = list(_BODY_END_RE.finditer(doc))
    if not ends:
        return doc + extra
    at = ends[-1].start()
    return doc[:at] + extra + doc[at:]


def html_document(inner: str, footer: str = "") -> str:
    """A designed email goes out exactly as written; a fragment gets a bare document
    around it (no width or font of ours, so the design is not changed)."""
    if not _FULL_DOC_RE.search(inner):
        inner = ("<!doctype html><html><head><meta charset='utf-8'>"
                 "<meta name='viewport' content='width=device-width,initial-scale=1'></head>"
                 f"<body style='margin:0;padding:0'>{inner}</body></html>")
    return before_body_end(inner, footer) if footer else inner


def html_to_text(doc: str) -> str:
    """The plain-text part, for mail apps that do not show HTML."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(doc or "", "html.parser")
    for t in soup(["script", "style", "head", "title"]):
        t.decompose()
    for a in soup.find_all("a"):
        href, label = a.get("href") or "", a.get_text(" ", strip=True)
        if href.startswith(("http://", "https://")) and href != label:
            a.replace_with(f"{label} ({href}) ")
    for t in soup.find_all(["br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"]):
        t.append("\n")
    lines = [re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in soup.get_text().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def body_warnings(body: str, doc: str) -> list:
    """Things that look fine in the preview but break in real mail apps."""
    out = []
    if re.search(r"<script\b|\son\w+\s*=\s*[\"']|<form\b", body or "", re.I):
        out.append("Mail apps remove scripts and forms. Use links, or insert a poll.")
    if re.search(r"src\s*=\s*[\"']data:", body or "", re.I):
        out.append("Pictures embedded in the HTML (data:) do not show in Gmail or Outlook. Use Insert image instead.")
    if re.search(r"<img\b[^>]*\bsrc\s*=\s*[\"'](?!https?:|data:|cid:|\[\[)[^\"']+", body or "", re.I):
        out.append("Some pictures point to files on your computer and will not show. Use Insert image, or a full https:// address.")
    if re.search(r"<link\b[^>]*stylesheet", body or "", re.I):
        out.append("Linked style sheets are ignored by most mail apps. Put the styles inside the HTML.")
    if len((doc or "").encode("utf-8")) > GMAIL_CLIP_BYTES:
        out.append("This email is over 102 KB. Gmail will cut it off, and may not count it as opened.")
    return out


# ── Polls ────────────────────────────────────────────────

def option_label(opt, i: int) -> str:
    text = opt if isinstance(opt, str) else (opt or {}).get("text")
    return (text or "").strip() or f"Option {i + 1}"


def render_poll(poll_id: int, title: str, questions: list) -> str:
    """The first choice question as buttons (tables + inline styles: Outlook needs
    them). Remaining questions are answered on the page a button opens."""
    font = "font-family:Arial,Helvetica,sans-serif;"
    qi = next((i for i, q in enumerate(questions) if q.get("type", "choice") != "text" and q.get("options")), None)

    def button(href, label):
        return (f"<tr><td style='padding:0 0 8px'><table role='presentation' width='100%' cellpadding='0' cellspacing='0' border='0'>"
                f"<tr><td bgcolor='#ffffff' style='border:1px solid #3ea151;border-radius:8px'>"
                f"<a href='{href}' style='display:block;padding:12px 16px;{font}font-size:15px;line-height:20px;"
                f"color:#1f6f31;font-weight:bold;text-decoration:none'>{html.escape(label)}</a></td></tr></table></td></tr>")

    if qi is None:
        heading, rows, note = title, button(f"tq-vote:{poll_id}", "Answer the poll"), ""
    else:
        q = questions[qi]
        heading = q.get("title") or title
        rows = "".join(button(f"tq-vote:{poll_id}/{qi}/{oi}", option_label(o, oi)) for oi, o in enumerate(q["options"]))
        more = len(questions) - 1
        note = "Tap an answer to confirm it."
        if q.get("allow_multiple"):
            note = "Tap an answer. You can choose more on the next page."
        if more:
            note += f" {more} more question{'s' if more != 1 else ''} on the next page."
        note = f"<tr><td style='{font}font-size:12px;color:#64748b'>{note}</td></tr>"
    return ("<table role='presentation' width='100%' cellpadding='0' cellspacing='0' border='0' style='margin:16px 0;max-width:600px'>"
            "<tr><td bgcolor='#f6faf7' style='padding:18px;border:1px solid #d7e8db;border-radius:10px'>"
            "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' border='0'>"
            f"<tr><td style='padding:0 0 12px;{font}font-size:17px;line-height:23px;font-weight:bold;color:#1f2937'>{html.escape(heading)}</td></tr>"
            f"{rows}{note}</table></td></tr></table>")


def poll_ids(body: str) -> list:
    return list(dict.fromkeys(int(x) for x in POLL_TOKEN_RE.findall(body or "")))


def has_poll(stored_body: str, poll_id: int) -> bool:
    return any(int(m.group(1)) == poll_id for m in _VOTE_HREF_RE.finditer(stored_body or ""))


def inert(stored_body):
    """For showing inside the app: the poll buttons do nothing."""
    return _VOTE_HREF_RE.sub("#", stored_body) if stored_body else stored_body


# ── Tracking ─────────────────────────────────────────────

def sign_url(token: str, url: str) -> str:
    """So the redirect only goes where an email of ours pointed (no open redirect)."""
    return hmac.new(settings.SECRET_KEY.encode(), f"{token}|{url}".encode(), hashlib.sha256).hexdigest()[:32]


def valid_signature(token: str, url: str, sig: str) -> bool:
    return hmac.compare_digest(sign_url(token, url).encode(), (sig or "").encode())


def _live_polls(stored_body: str, base: str, token: str) -> str:
    def vote(m):
        url = f"{base}/public/dr-comms/poll/{token}/{m.group(1)}"
        return f"{url}?q={m.group(2)}&amp;o={m.group(3)}" if m.group(2) else url
    return _VOTE_HREF_RE.sub(vote, stored_body or "")


def for_portal(stored_body: str, base: str, token) -> str:
    """The email as its own doctor reads it in the portal: polls work, links open in
    a new tab (it is shown in a sandboxed frame)."""
    doc = _live_polls(stored_body, base, token) if token else inert(stored_body)
    head = _HEAD_RE.search(doc or "")
    at = head.end() if head else 0
    tag = "<base target='_blank'>"
    return doc[:at] + tag + doc[at:] if head else html_document(tag + doc)


def instrument(stored_body: str, base: str, token: str) -> tuple:
    """(html to send, plain text to send) for one email with its own token."""
    doc = _live_polls(stored_body, base, token)
    text = html_to_text(doc)

    def link(m):
        url = html.unescape(m.group(3)).strip()
        if not re.match(r"https?://", url, re.I) or _OWN_LINK_RE.search(url):
            return m.group(0)
        q = urlencode({"u": url, "s": sign_url(token, url)})
        return f"{m.group(1)}{m.group(2)}{html.escape(f'{base}/public/dr-comms/click/{token}?{q}')}{m.group(2)}"
    doc = _HREF_RE.sub(link, doc)
    pixel = (f"<img src='{base}/public/dr-comms/open/{token}.gif' width='1' height='1' alt='' "
             "style='display:block;width:1px;height:1px;border:0'>")
    return before_body_end(doc, pixel), text
