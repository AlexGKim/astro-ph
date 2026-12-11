import logging
import os
import re

logger = logging.getLogger(__name__)

WATCHLIST_PATH = "watchlist.txt"


def load_watchlist(path=WATCHLIST_PATH):
    """Names from the watchlist file, skipping blank lines and # comments."""
    if not os.path.exists(path):
        return []
    with open(path) as f:
        lines = [line.split("#", 1)[0].strip() for line in f]
    return [line for line in lines if line]


def watched_names(paper, names):
    """The watchlist names that appear in the paper's author list."""
    authors = paper.get("authors", "")
    return [
        name
        for name in names
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", authors, re.IGNORECASE)
    ]
