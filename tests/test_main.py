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
@patch("main.filter_papers")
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
    mock_filter.return_value = ["123"]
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
@patch("main.filter_papers")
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
    mock_filter.return_value = ["2612.05933"]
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
