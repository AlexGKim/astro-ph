import logging
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

USER_AGENT = "astro-ph-daily-summarizer/1.0"

# arXiv answers bursts with 403 or 429, and outages with 5xx: worth waiting out.
RETRYABLE_STATUS = {403, 429, 500, 502, 503, 504}


def fetch_bytes(url, max_attempts=4, backoff_seconds=30, timeout=60, sleep=time.sleep):
    """GET a URL, retrying rate limits and transient errors with growing waits.

    Raises the last error if every attempt fails.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, max_attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            if e.code not in RETRYABLE_STATUS or attempt == max_attempts:
                raise
            reason = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == max_attempts:
                raise
            reason = str(e)

        wait = backoff_seconds * 2 ** (attempt - 1)
        logger.warning(
            f"{reason} from {url}; retrying in {wait}s (attempt {attempt}/{max_attempts})"
        )
        sleep(wait)
