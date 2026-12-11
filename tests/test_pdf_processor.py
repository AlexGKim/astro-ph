from unittest.mock import MagicMock, patch

from pdf_processor import download_and_extract_text


@patch("pdf_processor.fitz.open")
@patch("pdf_processor.fetch_bytes")
def test_download_and_extract_text(mock_fetch, mock_fitz_open):
    mock_fetch.return_value = b"%PDF-bytes"
    mock_page = MagicMock()
    mock_page.get_text.return_value = "PDF text content"
    mock_doc = MagicMock()
    mock_doc.__iter__.return_value = [mock_page]
    mock_fitz_open.return_value.__enter__.return_value = mock_doc

    assert download_and_extract_text("2405.00001v1") == "PDF text content"
    assert mock_fetch.call_args[0][0] == "https://arxiv.org/pdf/2405.00001v1"
    mock_fitz_open.assert_called_once_with(stream=b"%PDF-bytes", filetype="pdf")


@patch("pdf_processor.fetch_bytes", side_effect=OSError("HTTP 429"))
def test_download_failure_returns_empty(mock_fetch, caplog):
    assert download_and_extract_text("2405.00001") == ""
    assert "Failed to download" in caplog.text
