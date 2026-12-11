import io
import urllib.error
from unittest.mock import MagicMock, patch

import pytest

from http_utils import fetch_bytes


def http_error(code):
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO())


def ok(body):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = body
    return response


@patch("http_utils.urllib.request.urlopen")
def test_retries_rate_limits_then_succeeds(mock_urlopen):
    mock_urlopen.side_effect = [http_error(429), http_error(403), ok(b"data")]
    waits = []
    assert fetch_bytes("https://x", backoff_seconds=1, sleep=waits.append) == b"data"
    assert waits == [1, 2]


@patch("http_utils.urllib.request.urlopen")
def test_gives_up_after_max_attempts(mock_urlopen):
    mock_urlopen.side_effect = http_error(429)
    with pytest.raises(urllib.error.HTTPError):
        fetch_bytes("https://x", max_attempts=3, sleep=lambda s: None)
    assert mock_urlopen.call_count == 3


@patch("http_utils.urllib.request.urlopen")
def test_does_not_retry_not_found(mock_urlopen):
    mock_urlopen.side_effect = http_error(404)
    with pytest.raises(urllib.error.HTTPError):
        fetch_bytes("https://x", sleep=lambda s: None)
    assert mock_urlopen.call_count == 1
