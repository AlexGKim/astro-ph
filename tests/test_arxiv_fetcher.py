import json
import os
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from arxiv_fetcher import (
    base_id,
    fetch_daily_astroph_papers,
    load_seen_ids,
    mark_seen,
    parse_feed,
)

SAMPLE = os.path.join(os.path.dirname(__file__), "data", "sample_rss.xml")


@pytest.fixture
def rss_bytes():
    with open(SAMPLE, "rb") as f:
        return f.read()


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2612.05933", "2612.05933"),
        ("2612.05933v1", "2612.05933"),
        ("arXiv:2612.05933v2", "2612.05933"),
        (" https://arxiv.org/abs/2612.05933v1 ", "2612.05933"),
        ("astro-ph/0601001v3", "astro-ph/0601001"),
    ],
)
def test_base_id(raw, expected):
    assert base_id(raw) == expected


def test_parse_feed_keeps_new_and_cross_only(rss_bytes):
    papers = parse_feed(rss_bytes)
    assert [p["arxiv_id"] for p in papers] == ["2612.15602v1", "2612.15642v1"]
    first = papers[0]
    assert first["title"].startswith("Galactic rotation curves")
    assert first["abstract"].startswith("We investigate whether")
    assert "Announce Type" not in first["abstract"]
    assert first["authors"] == "K. Sravan Kumar, Wolfgang J. R. Enzi, David Bacon"


@patch("arxiv_fetcher.fetch_bytes")
def test_fetch_skips_already_reported(mock_fetch, rss_bytes, tmp_path):
    mock_fetch.return_value = rss_bytes
    seen_path = str(tmp_path / "seen.json")
    with open(seen_path, "w") as f:
        json.dump({"2612.15602": "2026-12-10"}, f)

    papers = fetch_daily_astroph_papers(seen_path=seen_path)
    assert [p["arxiv_id"] for p in papers] == ["2612.15642v1"]

    # Debug mode ignores the history
    papers = fetch_daily_astroph_papers(debug=True, seen_path=seen_path)
    assert len(papers) == 2


@patch("arxiv_fetcher.fetch_bytes", side_effect=OSError("HTTP 429"))
def test_fetch_failure_returns_none(mock_fetch, tmp_path, caplog):
    assert fetch_daily_astroph_papers(seen_path=str(tmp_path / "s.json")) is None
    assert "Failed to fetch" in caplog.text


def test_mark_seen_prunes_old_entries(tmp_path):
    path = str(tmp_path / "seen.json")
    with open(path, "w") as f:
        json.dump({"2401.00001": "2026-01-01", "2612.00001": "2026-12-01"}, f)
    mark_seen([{"arxiv_id": "2612.15602v1"}], path=path,
              now=datetime(2026, 12, 11, tzinfo=timezone.utc))
    assert load_seen_ids(path) == {"2612.00001": "2026-12-01", "2612.15602": "2026-12-11"}


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Tom\\'as E. M\\\"uller-Bravo", "Tomás E. Müller-Bravo"),
        ("Lyman-{\\alpha} forest", "Lyman-α forest"),
        ("$\\Lambda$CDM and \\c{C}elik", "ΛCDM and Çelik"),
        ("$H_0$ from SNe", "$H_0$ from SNe"),
    ],
)
def test_clean_tex(raw, expected):
    from arxiv_fetcher import clean_tex
    assert clean_tex(raw) == expected
