from datetime import date, datetime

from run_stamp import load_last_success, missed_days, missed_note, save_success, should_run


def test_round_trip(tmp_path):
    path = str(tmp_path / "s.json")
    assert load_last_success(path) is None
    save_success(path, now=datetime(2026, 12, 14, 2, 0))
    assert load_last_success(path) == date(2026, 12, 14)


def test_corrupt_stamp_means_not_sent(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json")
    assert load_last_success(str(path)) is None


def test_should_run():
    now = datetime(2026, 12, 14, 9, 0)
    assert should_run(date(2026, 12, 14), now)[0] is False
    assert should_run(date(2026, 12, 13), now)[0] is True
    assert should_run(None, now)[0] is True
    early = datetime(2026, 12, 14, 1, 0)
    assert should_run(date(2026, 12, 13), early)[0] is False   # waits for 02:00
    assert should_run(date(2026, 12, 11), early)[0] is True    # a day was missed: go now


def test_missed_days_and_note():
    assert missed_days(date(2026, 12, 13), date(2026, 12, 14)) == []
    days = missed_days(date(2026, 12, 11), date(2026, 12, 14))
    assert days == [date(2026, 12, 12), date(2026, 12, 13)]
    assert "Sat Dec 12, Sun Dec 13" in missed_note(days)
    assert missed_note([]) is None
