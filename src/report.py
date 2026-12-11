"""Renders the daily digest as an HTML email with a plain-text alternative."""

from html import escape
from urllib.parse import quote

from arxiv_fetcher import base_id

ACCENT = "#1a56db"
MUTED = "#6b7280"
BORDER = "#e5e7eb"


def abs_link(paper):
    return f"https://arxiv.org/abs/{base_id(paper['arxiv_id'])}"


def pdf_link(paper):
    return f"https://arxiv.org/pdf/{base_id(paper['arxiv_id'])}"


def _short_authors(authors, n=3):
    names = [a.strip() for a in authors.split(",") if a.strip()]
    if len(names) <= n:
        return ", ".join(names)
    return ", ".join(names[:n]) + " et al."


def _badge(paper):
    return "★" if paper.get("watched") else str(paper["score"])


def subject_line(date_label, n_read, n_skim, n_screened):
    return f"astro-ph {date_label}: {n_read} to read, {n_skim} to skim (of {n_screened})"


VOTE_SUBJECT = "astro-ph vote: {vote} {arxiv_id}"


def vote_link(to, vote, paper):
    """A mailto: link that drafts a vote email to yourself; the next run reads it."""
    subject = VOTE_SUBJECT.format(vote=vote, arxiv_id=base_id(paper["arxiv_id"]))
    body = (f"Paper: {paper['title']}\n\nPress Send to record this vote. "
            "The next nightly run reads it, saves it to feedback/votes.csv and archives this email.")
    return f"mailto:{quote(to, safe='@')}?subject={quote(subject)}&body={quote(body)}"


def _vote_buttons(paper, to, small=False):
    if not to:
        return ""
    pad, size = ("1px 7px", "11px") if small else ("3px 10px", "12px")
    style = (f"display:inline-block;padding:{pad};margin-right:6px;border:1px solid {BORDER};"
             f"border-radius:12px;font-size:{size};color:#374151;text-decoration:none;white-space:nowrap")
    return (f'<a href="{escape(vote_link(to, "want", paper))}" style="{style}">👍 More like this</a>'
            f'<a href="{escape(vote_link(to, "skip", paper))}" style="{style}">👎 Not for me</a>')


def _anchor(paper):
    return "p" + base_id(paper["arxiv_id"]).replace(".", "-").replace("/", "-")


def _card_html(paper, summary, vote_to=None):
    e = escape
    head = (
        f'<div id="{_anchor(paper)}" style="border:1px solid {BORDER};border-radius:8px;padding:14px 16px;margin:14px 0">'
        f'<div style="font-size:16px;font-weight:600;line-height:1.3">'
        f'<a href="{abs_link(paper)}" style="color:{ACCENT};text-decoration:none">{e(paper["title"])}</a></div>'
        f'<div style="font-size:12px;color:{MUTED};margin-top:3px">{e(_short_authors(paper.get("authors", "")))}'
        f' · score {_badge(paper)} · <a href="{abs_link(paper)}" style="color:{MUTED}">abs</a>'
        f' · <a href="{pdf_link(paper)}" style="color:{MUTED}">pdf</a></div>'
    )
    if "error" in summary:
        body = f'<p style="margin:10px 0 0;color:{MUTED}">{e(summary["error"])}</p>'
    else:
        parts = []
        for label, key in (("TL;DR", "tldr"), ("Key number", "key_number"), ("Why it matters to you", "why_it_matters")):
            if summary.get(key):
                parts.append(f'<p style="margin:10px 0 0"><b>{label}</b> — {e(summary[key])}</p>')
        detail = []
        if summary.get("methods"):
            detail.append(f"<b>Methods.</b> {e(summary['methods'])}")
        if summary.get("findings"):
            detail.append("<b>Findings.</b><ul style=\"margin:4px 0 0;padding-left:18px\">"
                          + "".join(f"<li>{e(f)}</li>" for f in summary["findings"]) + "</ul>")
        if summary.get("caveats"):
            detail.append(f"<b>Caveats.</b> {e(summary['caveats'])}")
        if detail:
            parts.append(
                f'<div style="margin-top:10px;padding-top:8px;border-top:1px solid {BORDER};font-size:13px;color:#374151">'
                + "".join(f'<div style="margin-top:4px">{d}</div>' for d in detail) + "</div>"
            )
        body = "".join(parts)
    why = f'<div style="font-size:12px;color:{MUTED};margin-top:10px">Picked because: {e(paper.get("reason", ""))}</div>'
    buttons = _vote_buttons(paper, vote_to)
    if buttons:
        buttons = f'<div style="margin-top:10px">{buttons}</div>'
    return head + body + why + buttons + "</div>"


def render_html(date_label, n_screened, summarized, mentioned, note=None, vote_to=None, random_pick=None):
    """summarized: list of (paper, summary dict); mentioned: list of papers.

    vote_to: address the vote buttons draft to (your own); None leaves them out.
    """
    e = escape
    n_watch = sum(1 for p, _ in summarized if p.get("watched"))
    stats = f"{n_screened} papers screened · {len(summarized)} summarized · {len(mentioned)} to skim"
    if n_watch:
        stats += f" · {n_watch} from your watchlist"
    out = [
        '<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:680px;'
        'color:#111827;font-size:14px;line-height:1.5">',
        f'<h2 style="margin:0 0 2px">astro-ph digest · {e(date_label)}</h2>',
        f'<div style="color:{MUTED};font-size:13px;margin-bottom:12px">{stats}</div>',
    ]
    if note:
        out.append(f"<p>{e(note)}</p>")
    if summarized:
        rows = "".join(
            f'<tr style="border-top:1px solid {BORDER}"><td style="padding:5px 8px 5px 0;font-weight:600;vertical-align:top">{_badge(p)}</td>'
            f'<td style="padding:5px 8px 5px 0;vertical-align:top"><a href="#{_anchor(p)}" style="color:{ACCENT};text-decoration:none">{e(p["title"])}</a></td>'
            f'<td style="padding:5px 0;color:{MUTED};font-size:13px;vertical-align:top">{e(s.get("key_number") or p.get("reason", ""))}</td></tr>'
            for p, s in summarized
        )
        out.append(
            f'<table style="width:100%;border-collapse:collapse;font-size:13px">'
            f'<tr style="text-align:left;color:{MUTED};font-size:12px"><th style="padding:4px 8px 4px 0">Score</th>'
            f'<th style="padding:4px 8px 4px 0">Paper</th><th style="padding:4px 0">Key number</th></tr>{rows}</table>'
        )
        out.extend(_card_html(p, s, vote_to) for p, s in summarized)
    if mentioned:
        items = "".join(
            f'<li style="margin:4px 0"><a href="{abs_link(p)}" style="color:{ACCENT};text-decoration:none">{e(p["title"])}</a>'
            f' <span style="color:{MUTED}">({p["score"]}) — {e(p.get("reason", ""))}</span>'
            + (f'<div style="margin:3px 0 8px">{_vote_buttons(p, vote_to, small=True)}</div>' if vote_to else "")
            + "</li>"
            for p in mentioned
        )
        out.append(f'<h3 style="margin:20px 0 6px">Also worth a look</h3><ul style="margin:0;padding-left:18px">{items}</ul>')
    if random_pick:
        p = random_pick
        abstract = p.get("abstract", "")
        if len(abstract) > 400:
            abstract = abstract[:400].rsplit(" ", 1)[0] + "…"
        out.append(
            f'<h3 style="margin:20px 0 4px">Random pick</h3>'
            f'<div style="font-size:12px;color:{MUTED};margin-bottom:6px">One paper the filter scored low, chosen at random. '
            "Vote 👍 if it is a topic you want more of.</div>"
            f'<div style="border:1px dashed {BORDER};border-radius:8px;padding:10px 14px">'
            f'<a href="{abs_link(p)}" style="color:{ACCENT};text-decoration:none;font-weight:600">{e(p["title"])}</a>'
            f'<div style="font-size:12px;color:{MUTED};margin-top:2px">{e(_short_authors(p.get("authors", "")))}'
            f' · score {p["score"]} — {e(p.get("reason", ""))}</div>'
            f'<div style="font-size:13px;color:#374151;margin-top:6px">{e(abstract)}</div>'
            + (f'<div style="margin-top:8px">{_vote_buttons(p, vote_to, small=True)}</div>' if vote_to else "")
            + "</div>"
        )
    if vote_to and (summarized or mentioned or random_pick):
        out.append(f'<p style="margin-top:20px;font-size:12px;color:{MUTED}">The 👍/👎 buttons draft an email to '
                   "yourself; press Send and the next run records the vote in feedback/votes.csv.</p>")
    out.append("</div>")
    return "".join(out)


def render_text(date_label, n_screened, summarized, mentioned, note=None, random_pick=None):
    lines = [f"astro-ph digest · {date_label}", f"{n_screened} papers screened", ""]
    if note:
        lines += [note, ""]
    for p, s in summarized:
        lines += [f"[{_badge(p)}] {p['title']}", abs_link(p)]
        if "error" in s:
            lines.append(s["error"])
        else:
            for label, key in (("TL;DR", "tldr"), ("Key number", "key_number"), ("Why it matters", "why_it_matters")):
                if s.get(key):
                    lines.append(f"{label}: {s[key]}")
        lines += [f"Picked because: {p.get('reason', '')}", ""]
    if mentioned:
        lines.append("Also worth a look:")
        lines += [f"- ({p['score']}) {p['title']} {abs_link(p)}" for p in mentioned]
    if random_pick:
        lines += ["", "Random pick (scored low):",
                  f"- ({random_pick['score']}) {random_pick['title']} {abs_link(random_pick)}"]
    return "\n".join(lines)
