import csv
from datetime import datetime, timezone
from unittest.mock import MagicMock
from urllib.parse import parse_qs, unquote, urlparse

from report import render_html, vote_link
from vote_inbox import QUERY, collect_votes

PAPER = {"arxiv_id": "2612.15859v1", "title": "Can peculiar flows drive apparent phantom dark energy?",
         "authors": "A", "score": 7, "reason": "r"}


def test_vote_link_drafts_email_to_self():
    link = vote_link("me@example.com", "skip", PAPER)
    parsed = urlparse(link)
    assert parsed.scheme == "mailto" and unquote(parsed.path) == "me@example.com"
    q = parse_qs(parsed.query)
    assert q["subject"] == ["astro-ph vote: skip 2612.15859"]
    assert q["body"][0].startswith("Paper: Can peculiar flows")


def test_buttons_only_with_address():
    with_buttons = render_html("Fri", 1, [(PAPER, {"tldr": "t"})], [dict(PAPER, arxiv_id="1")], vote_to="me@example.com")
    assert with_buttons.count("👎 Not for me") == 2 and "👍 More like this" in with_buttons
    assert "Not for me" not in render_html("Fri", 1, [(PAPER, {"tldr": "t"})], [])


def fake_service(messages):
    service = MagicMock()
    msgs = service.users.return_value.messages.return_value
    msgs.list.return_value.execute.return_value = {"messages": [{"id": m["id"]} for m in messages]}
    by_id = {m["id"]: m for m in messages}
    msgs.get.side_effect = lambda userId, id, **kw: MagicMock(execute=MagicMock(return_value=by_id[id]))
    return service, msgs


def msg(id, subject, snippet=""):
    return {"id": id, "snippet": snippet, "payload": {"headers": [{"name": "Subject", "value": subject}]}}


def test_collect_votes_appends_and_archives(tmp_path):
    path = tmp_path / "votes.csv"
    path.write_text("date,arxiv_id,vote,title\n2026-12-11,1,Want,Old\n")
    service, msgs = fake_service([
        msg("a", "astro-ph vote: skip 2612.15859", "Paper: Can peculiar flows drive apparent phantom dark energy? Press Send to record"),
        msg("b", "Re: astro-ph vote: WANT 2612.16661", "Paper: SN 2026ahvu &amp; friends"),
        msg("c", "astro-ph vote: hmm 1", ""),
    ])
    n = collect_votes(service, path=str(path), now=datetime(2026, 12, 12, tzinfo=timezone.utc))
    assert n == 2
    assert msgs.list.call_args.kwargs["q"] == QUERY
    rows = list(csv.reader(path.open()))
    assert rows[-2:] == [
        ["2026-12-12", "2612.15859", "Skip", "Can peculiar flows drive apparent phantom dark energy?"],
        ["2026-12-12", "2612.16661", "Want", "SN 2026ahvu & friends"],
    ]
    body = msgs.batchModify.call_args.kwargs["body"]
    assert body == {"ids": ["a", "b"], "removeLabelIds": ["INBOX"]}


def test_collect_votes_nothing(tmp_path):
    service, msgs = fake_service([])
    assert collect_votes(service, path=str(tmp_path / "v.csv")) == 0
    msgs.batchModify.assert_not_called()
