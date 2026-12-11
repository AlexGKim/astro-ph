import pytest
import sys
import logging
from unittest.mock import patch, MagicMock
from main import main


@patch("main.fetch_daily_astroph_papers")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_no_papers_found(mock_parse_args, mock_fetch, caplog):
    mock_parse_args.return_value = MagicMock(
        dry_run=True, email="test@example.com", debug=False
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
        dry_run=False, email="test@example.com", debug=False
    )
    mock_fetch.return_value = [
        {"arxiv_id": "123", "title": "Test Paper", "abstract": "Stuff"}
    ]
    mock_filter.return_value = {"123": {"score": 8, "reason": "r"}}
    mock_download.return_value = "Extracted PDF text"
    mock_summarize.return_value = "## Summary"
    mock_send.return_value = True

    with patch.object(sys, "argv", ["main.py", "--email", "test@example.com"]):
        main()

    mock_send.assert_called_once()
    args = mock_send.call_args[0]
    assert args[1] == "test@example.com"
    assert "## Summary" in args[3]


@patch("main.get_gmail_service")
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_gmail_auth_failure(mock_parse_args, mock_get_gmail, caplog):
    mock_parse_args.return_value = MagicMock(
        dry_run=False, email="test@example.com", debug=False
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
    mock_parse_args.return_value = MagicMock(dry_run=False, email="t@example.com", debug=False)
    papers = [
        {"arxiv_id": "2612.05933v1", "title": "A", "abstract": "x"},
        {"arxiv_id": "2612.05932v1", "title": "B", "abstract": "y"},
    ]
    mock_fetch.return_value = papers
    mock_filter.return_value = {"2612.05933": {"score": 9, "reason": "r"}, "2612.05932": {"score": 2, "reason": "no"}}
    mock_download.return_value = "text"
    mock_summarize.return_value = "## Summary A"
    mock_send.return_value = True

    main()

    mock_download.assert_called_once_with("2612.05933v1")
    mock_mark_seen.assert_called_once_with(papers)


@patch("main.fetch_daily_astroph_papers", return_value=None)
@patch("main.argparse.ArgumentParser.parse_args")
def test_main_reports_fetch_failure(mock_parse_args, mock_fetch, capsys, caplog):
    mock_parse_args.return_value = MagicMock(dry_run=True, email="t@example.com", debug=False)
    main()
    assert "could not reach arXiv" in capsys.readouterr().out


from main import rank_papers, screen_and_report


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


@patch("main.load_watchlist", return_value=[])
@patch("main.summarize_paper", return_value="## [T1](link)")
@patch("main.download_and_extract_text", side_effect=["text", ""])
@patch("main.score_papers")
def test_screen_and_report_layout(mock_score, mock_dl, mock_sum, mock_wl):
    mock_score.return_value = {
        "2612.00001": {"score": 9, "reason": "core"},
        "2612.00002": {"score": 8, "reason": "good"},
        "2612.00003": {"score": 4, "reason": "maybe"},
    }
    report = screen_and_report([_p(1), _p(2), _p(3)])
    assert "## [T1](link)" in report
    assert "*Why it was picked (score 9/10): core*" in report
    assert "## Also worth a look" in report
    assert "- [T2](https://arxiv.org/abs/2612.00002) (score 8): good (full text unavailable)" in report
    assert "- [T3](https://arxiv.org/abs/2612.00003) (score 4): maybe" in report


@patch("main.load_watchlist", return_value=[])
@patch("main.score_papers", return_value={})
def test_screen_and_report_nothing(mock_score, mock_wl):
    assert "None of today's 2 papers matched" in screen_and_report([_p(1), _p(2)])
