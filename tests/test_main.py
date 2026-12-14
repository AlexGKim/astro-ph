import pytest
import sys
import logging
from unittest.mock import patch, MagicMock
from main import main


@pytest.fixture(autouse=True)
def stamp_in_tmp(tmp_path, monkeypatch):
    """Keep the last-run stamp out of the repo while testing."""
    import run_stamp
    path = str(tmp_path / "last_run.json")
    monkeypatch.setattr("main.load_last_success", lambda: run_stamp.load_last_success(path))
    monkeypatch.setattr("main.save_success", lambda: run_stamp.save_success(path))
    return path


@pytest.fixture(autouse=True)
def no_vote_collection():
    with patch("main.collect_votes", return_value=0) as m:
        yield m


@patch("main.fetch_daily_astroph_papers")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_no_papers_found(mock_parse_args, mock_fetch, caplog):
    mock_parse_args.return_value = MagicMock(
        dry_run=True, email="test@example.com", debug=False, catch_up=False
    )
    mock_fetch.return_value = []

    with caplog.at_level(logging.INFO):
        with patch.object(sys, "argv", ["main.py", "--email", "test@example.com"]):
            main()

    assert "No recent astro-ph papers found." in caplog.text


@patch("main.get_gmail_service")
@patch("main.fetch_daily_astroph_papers")
@patch("main.score_papers")
@patch("main.download_and_extract_text")
@patch("main.summarize_paper")
@patch("main.send_email")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_happy_path(
    mock_parse_args,
    mock_send,
    mock_summarize,
    mock_download,
    mock_filter,
    mock_fetch,
    mock_get_gmail,
):
    mock_parse_args.return_value = MagicMock(
        dry_run=False, email="test@example.com", debug=False, catch_up=False
    )
    mock_fetch.return_value = [
        {"arxiv_id": "123", "title": "Test Paper", "abstract": "Stuff"}
    ]
    mock_filter.return_value = {"123": {"score": 8, "reason": "r"}}
    mock_download.return_value = "Extracted PDF text"
    mock_summarize.return_value = {"tldr": "Short summary", "key_number": "", "why_it_matters": "",
                                   "methods": "", "findings": [], "caveats": ""}
    mock_send.return_value = True

    with patch.object(sys, "argv", ["main.py", "--email", "test@example.com"]), \
         patch("main.load_interests", return_value="x"), patch("main.load_watchlist", return_value=[]):
        main()

    mock_send.assert_called_once()
    args = mock_send.call_args[0]
    assert args[1] == "test@example.com"
    assert "1 to read" in args[2]
    assert "Short summary" in args[3]
    assert "Short summary" in args[4] and "<div" in args[4]


@patch("main.get_gmail_service")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_gmail_auth_failure(mock_parse_args, mock_get_gmail, caplog):
    mock_parse_args.return_value = MagicMock(
        dry_run=False, email="test@example.com", debug=False, catch_up=False
    )
    mock_get_gmail.side_effect = Exception("Credentials not found")

    with caplog.at_level(logging.ERROR):
        with patch.object(sys, "argv", ["main.py", "--email", "test@example.com"]):
            main()

    assert "Gmail authentication failed" in caplog.text


@patch("main.mark_seen")
@patch("main.get_gmail_service")
@patch("main.fetch_daily_astroph_papers")
@patch("main.score_papers")
@patch("main.download_and_extract_text")
@patch("main.summarize_paper")
@patch("main.send_email")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_matches_ids_without_version_and_marks_seen(
    mock_parse_args, mock_send, mock_summarize, mock_download, mock_filter,
    mock_fetch, mock_get_gmail, mock_mark_seen,
):
    mock_parse_args.return_value = MagicMock(dry_run=False, email="t@example.com", debug=False, catch_up=False)
    papers = [
        {"arxiv_id": "2612.05933v1", "title": "A", "abstract": "x"},
        {"arxiv_id": "2612.05932v1", "title": "B", "abstract": "y"},
    ]
    mock_fetch.return_value = papers
    mock_filter.return_value = {"2612.05933": {"score": 9, "reason": "r"}, "2612.05932": {"score": 2, "reason": "no"}}
    mock_download.return_value = "text"
    mock_summarize.return_value = {"tldr": "A"}
    mock_send.return_value = True

    with patch("main.load_interests", return_value="x"), patch("main.load_watchlist", return_value=[]):
        main()

    mock_download.assert_called_once_with("2612.05933v1")
    mock_mark_seen.assert_called_once_with(papers)


@patch("main.fetch_daily_astroph_papers", return_value=None)
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_reports_fetch_failure(mock_parse_args, mock_fetch, capsys, caplog):
    mock_parse_args.return_value = MagicMock(dry_run=True, email="t@example.com", debug=False, catch_up=False)
    with patch("main.open", create=True):
        main()
    assert "could not reach arXiv" in capsys.readouterr().out


from main import build_digest, rank_papers


def _p(i, authors="X. Y"):
    return {"arxiv_id": f"2612.0000{i}v1", "title": f"T{i}", "abstract": "a", "authors": authors}


def test_rank_papers_tiers_and_watchlist():
    papers = [_p(1), _p(2), _p(3), _p(4, "Alex G. Kim, Z. Q")]
    scores = {
        "2612.00001": {"score": 9, "reason": "core"},
        "2612.00002": {"score": 5, "reason": "maybe"},
        "2612.00003": {"score": 1, "reason": "no"},
        "2612.00004": {"score": 2, "reason": "low"},
    }
    summarize, mention = rank_papers(papers, scores, ["Alex G. Kim"])
    assert [p["arxiv_id"] for p in summarize] == ["2612.00004v1", "2612.00001v1"]
    assert summarize[0]["reason"].startswith("Watchlist: Alex G. Kim")
    assert [p["arxiv_id"] for p in mention] == ["2612.00002v1"]


@patch("main.MAX_SUMMARIES", 1)
def test_rank_papers_overflow_goes_to_mention():
    papers = [_p(1), _p(2)]
    scores = {"2612.00001": {"score": 8, "reason": "a"}, "2612.00002": {"score": 9, "reason": "b"}}
    summarize, mention = rank_papers(papers, scores, [])
    assert [p["arxiv_id"] for p in summarize] == ["2612.00002v1"]
    assert [p["arxiv_id"] for p in mention] == ["2612.00001v1"]


@patch("main.load_interests", return_value="profile")
@patch("main.load_watchlist", return_value=[])
@patch("main.summarize_paper", return_value={"tldr": "T1 short", "key_number": "H0 = 70", "why_it_matters": "SN",
                                              "methods": "m", "findings": ["f1"], "caveats": ""})
@patch("main.download_and_extract_text", side_effect=["text", ""])
@patch("main.score_papers")
def test_build_digest_layout(mock_score, mock_dl, mock_sum, mock_wl, mock_int):
    mock_score.return_value = {
        "2612.00001": {"score": 9, "reason": "core"},
        "2612.00002": {"score": 8, "reason": "good"},
        "2612.00003": {"score": 4, "reason": "maybe"},
    }
    subject, text, html = build_digest([_p(1), _p(2), _p(3)], date_label="Fri Dec 11")
    assert subject == "astro-ph Fri Dec 11: 1 to read, 2 to skim (of 3)"
    assert mock_sum.call_args.kwargs["interests"] == "profile"
    assert "H0 = 70" in html and "Also worth a look" in html
    assert "good (full text unavailable)" in html
    assert "https://arxiv.org/abs/2612.00003" in text


@patch("main.load_watchlist", return_value=[])
@patch("main.score_papers", return_value={})
def test_build_digest_nothing(mock_score, mock_wl):
    subject, text, html = build_digest([_p(1), _p(2)], date_label="Mon")
    assert "None of today's 2 papers matched" in text
    assert subject.startswith("astro-ph Mon: 0 to read, 0 to skim")


def test_build_digest_with_note():
    subject, text, html = build_digest(None, note="Could not reach arXiv", date_label="Mon")
    assert "Could not reach arXiv" in text and "Could not reach arXiv" in html


def test_pick_random_low_excludes_shown_and_high():
    import random as _r
    from main import pick_random_low
    papers = [_p(1), _p(2), _p(3), _p(4)]
    scores = {
        "2612.00001": {"score": 9, "reason": "a"},
        "2612.00002": {"score": 2, "reason": "b"},
        "2612.00003": {"score": 0, "reason": "c"},
    }
    picks = {pick_random_low(papers, scores, {"2612.00003"}, rng=_r.Random(i))["arxiv_id"] for i in range(20)}
    assert picks == {"2612.00002v1"}
    assert pick_random_low(papers, {"2612.00001": {"score": 9, "reason": "a"}}, set()) is None


@patch("main.random.choice", side_effect=lambda pool: pool[0])
@patch("main.load_watchlist", return_value=[])
@patch("main.score_papers", return_value={"2612.00001": {"score": 1, "reason": "galaxies"}})
def test_build_digest_includes_random_pick(mock_score, mock_wl, mock_choice):
    subject, text, html = build_digest([_p(1)], date_label="Mon", vote_to="me@example.com")
    assert "Random pick" in html and "T1" in html and "Not for me" in html
    assert "Random pick (scored low):" in text


@patch("main.get_gmail_service")
@patch("main.fetch_daily_astroph_papers")
@patch("main.argparse.ArgumentParser.parse_args")
def test_catch_up_quits_when_today_already_sent(mock_parse_args, mock_fetch, mock_gmail, stamp_in_tmp):
    import run_stamp
    run_stamp.save_success(stamp_in_tmp)
    mock_parse_args.return_value = MagicMock(dry_run=False, email="t@example.com", debug=False, catch_up=True)
    main()
    mock_gmail.assert_not_called()
    mock_fetch.assert_not_called()


@patch("main.send_email")
@patch("main.get_gmail_service")
@patch("main.fetch_daily_astroph_papers", return_value=None)
@patch("main.argparse.ArgumentParser.parse_args")
def test_catch_up_sends_nothing_when_arxiv_unreachable(mock_parse_args, mock_fetch, mock_gmail, mock_send,
                                                       stamp_in_tmp):
    import os
    mock_parse_args.return_value = MagicMock(dry_run=False, email="t@example.com", debug=False, catch_up=True)
    main()
    mock_send.assert_not_called()
    assert not os.path.exists(stamp_in_tmp)


@patch("main.send_email", return_value=True)
@patch("main.get_gmail_service")
@patch("main.fetch_daily_astroph_papers", return_value=[])
@patch("main.argparse.ArgumentParser.parse_args")
def test_catch_up_run_records_success_and_notes_missed_days(mock_parse_args, mock_fetch, mock_gmail, mock_send,
                                                             stamp_in_tmp):
    import json
    from datetime import date, timedelta
    with open(stamp_in_tmp, "w") as f:
        json.dump({"date": (date.today() - timedelta(days=3)).isoformat()}, f)
    mock_parse_args.return_value = MagicMock(dry_run=False, email="t@example.com", debug=False, catch_up=True)
    main()
    text = mock_send.call_args[0][3]
    assert "No digest went out on" in text
    with open(stamp_in_tmp) as f:
        assert json.load(f)["date"] == date.today().isoformat()
