"""Turn briefing text into plain blocks. Content is data: no markup, links or commands survive."""
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
DUE = {"morning": time(6, 20), "nightly": time(19, 20)}  # update time plus 20 minutes' grace

# Order matters: "Tomorrow's priorities" is a next step.
SECTIONS = (
    ("accomplishments", re.compile(r"accomplish|completed|\bwins?\b|\bdone\b", re.I)),
    ("next", re.compile(r"next[ -]steps?|tomorrow|follow[ -]?ups?|carry", re.I)),
    ("priorities", re.compile(r"priorit|top (3|three)|\bfocus\b", re.I)),
    ("schedule", re.compile(r"schedule|calendar|agenda|appointments", re.I)),
)
# A whole line, or the words before a colon, that is only a section name.
LABEL = re.compile(
    r"(?:(?:today['’]?s|tomorrow['’]?s|top(?: 3| three)?|key|main|confirmed|completed) )*"
    r"(?:priorit(?:y|ies)|focus|schedule|calendar|agenda|appointments|accomplishments?|completed"
    r"|done|wins?|next[ -]steps?|follow[ -]?ups?|tomorrow)(?: (?:for )?(?:today|tomorrow))?", re.I)
_OTHER_LABEL = re.compile(r"[A-Z][\w'’-]*(?: [\w'’-]+){0,3}: ")
INLINE = 7  # level of headings that are plain text rather than document headings
MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MONTH_DAY = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?"
    r"(?:,? (20\d\d))?\b", re.I)


@dataclass(frozen=True)
class Block:
    kind: str  # heading, bullet, check, para
    text: str
    level: int = 0
    done: bool = False


def clean(text):
    """Drop control, bidi-override and other invisible format characters."""
    return "".join(c for c in text.replace("\r\n", "\n").replace("\t", "    ")
                   if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs"))


def inline(s):
    s = re.sub(r"\\([!-/:-@\[-`{-~])", lambda m: chr(0xE000 + ord(m[1])), s)
    s = re.sub(r"!\[([^\]]*)\](\[[^\]]*\]|\([^)]*\))", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)
    s = re.sub(r"(?<!\w)([*_])(\S(?:.*?\S)?)\1(?!\w)", r"\2", s)
    s = s.replace("`", "")
    return re.sub("[\uE000-\uE07F]", lambda m: chr(ord(m[0]) - 0xE000), s).strip()


def classify(heading):
    return next((k for k, rx in SECTIONS if rx.search(heading)), None)


def blocks(text):
    out = []
    for raw in clean(text).split("\n"):
        line = raw.strip()
        if not line or re.match(r"\[[^\]]+\]: ?<?data:", line) or re.fullmatch(r"[-*_ ]{3,}", line):
            continue
        if m := re.match(r"(#{1,6})\s+(.*)", line):
            if t := inline(m[2]):
                out.append(Block("heading", t, len(m[1])))
        elif m := re.match(r"(?:[-*•]\s+)?(?:\[([ xX])\]|([☐☑✅]))\s+(.*)", line):
            out.append(Block("check", inline(m[3]), done=(m[1] or "").lower() == "x"
                             or (m[2] or "") in ("☑", "✅")))
        elif m := re.match(r"[-*•]\s+(.*)", line):
            out.append(Block("bullet", inline(m[1])))
        elif line.startswith("|"):
            cells = [inline(c) for c in re.split(r"(?<!\\)\|", line.strip("|"))]
            if all(re.fullmatch(r":?-+:?|", c) for c in cells):
                if out and out[-1].kind == "bullet":
                    out.pop()  # the row above the rule is only column names
            else:
                out.append(Block("bullet", "  ·  ".join(c for c in cells if c)))
        else:
            t = inline(line)
            bold = re.fullmatch(r"\*\*[^*]+\*\*:?", line)
            named = len(t) < 60 and classify(t) and (t.endswith(":") or t.isupper())
            before, colon, after = t.partition(":")
            if bold or named or LABEL.fullmatch(t):
                out.append(Block("heading", t.rstrip(":"), INLINE))
            elif colon and after.strip() and LABEL.fullmatch(before.strip()):
                out.append(Block("heading", before.strip(), INLINE))
                out.append(Block("para", after.strip()))
            elif t:
                out.append(Block("para", t))
    return out


def sections(items):
    found, key, level = {}, None, 0
    for b in items:
        if b.kind == "heading":
            k = classify(b.text)
            if k or b.level <= level:
                key, level = k, b.level
                continue
        elif b.kind == "para" and level == INLINE and _OTHER_LABEL.match(b.text):
            key = None  # "Another label: ..." starts something else
        if key:
            found.setdefault(key, []).append(b)
    return found


def _date(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def briefing_date(items, modified):
    """Return (date, stated). Falls back to the file's modification date."""
    for b in items[:20]:
        if m := re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", b.text):
            found = _date(*m.groups())
        elif m := re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", b.text):
            found = _date(m[3], m[1], m[2])
        elif m := _MONTH_DAY.search(b.text):
            labelled = b.kind == "heading" or re.search(r"date|updated|briefing", b.text, re.I)
            if not m[3] and not labelled:
                continue
            found = _date(m[3] or modified.year, MONTHS[m[1].lower()], m[2])
            if found and not m[3] and found - modified.date() > timedelta(days=180):
                found = _date(found.year - 1, found.month, found.day)
        else:
            continue
        if found:
            return found, True
    return modified.date(), False


def update_status(items):
    for b in items[:20]:
        if re.match(r"((update )?status|updated)\s*:\s*\S", b.text, re.I):
            return b.text
    return ""


def expected_date(kind, now):
    now = now.astimezone(CENTRAL)
    return now.date() if now.time() >= DUE[kind] else now.date() - timedelta(days=1)


def is_stale(kind, when, now):
    return when < expected_date(kind, now)


def parse_time(iso):
    return datetime.fromisoformat(iso).astimezone(CENTRAL)
