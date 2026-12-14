"""Remembers the day of the last digest that went out, so launchd can retry missed runs.

launchd starts the job at login, hourly and at 02:00. With --catch-up, a run
quits at once if today's digest already went out, so retries never send twice.
"""
import json
import logging
import os
from datetime import date, datetime, timedelta

logger = logging.getLogger(__name__)

LAST_RUN_PATH = "last_run.json"

# The usual run time. A catch-up start just before it waits for it, unless a day was missed.
DEFAULT_NOT_BEFORE_HOUR = 2


def load_last_success(path=LAST_RUN_PATH):
    """The local date of the last digest sent, or None if unknown."""
    try:
        with open(path) as f:
            return date.fromisoformat(json.load(f)["date"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.warning(f"Could not read {path} ({e}); treating today's digest as not sent.")
        return None


def save_success(path=LAST_RUN_PATH, now=None):
    now = now or datetime.now()
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"date": now.date().isoformat(), "sent_at": now.isoformat(timespec="seconds")}, f)
    os.replace(tmp, path)


def should_run(last, now=None, not_before_hour=DEFAULT_NOT_BEFORE_HOUR):
    """(run?, reason) for a catch-up start."""
    now = now or datetime.now()
    today = now.date()
    if last is not None and last >= today:
        return False, f"today's digest already went out ({last.isoformat()})"
    if last == today - timedelta(days=1) and now.hour < not_before_hour:
        return False, f"waiting for the {not_before_hour:02d}:00 run"
    return True, "no digest sent yet today"


def missed_days(last, today=None):
    """Days between the last digest and today that got no digest."""
    today = today or date.today()
    if last is None:
        return []
    return [last + timedelta(days=i) for i in range(1, (today - last).days)]


def missed_note(days):
    """A line for the top of the email when earlier days got no digest, else None."""
    if not days:
        return None
    labels = ", ".join(d.strftime("%a %b %-d") for d in days)
    return (f"No digest went out on {labels} (the Mac was off or offline). arXiv's feed only "
            "holds its latest announcement, so papers announced in between may be missing.")
