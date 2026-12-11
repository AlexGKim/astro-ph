import logging

import fitz  # PyMuPDF

from http_utils import fetch_bytes

PDF_URL = "https://arxiv.org/pdf/{arxiv_id}"


def download_and_extract_text(arxiv_id, max_attempts=4):
    """Downloads a paper's PDF straight from arxiv.org and extracts its text.

    Rate limits and transient errors are retried with growing waits.
    Returns "" if the PDF cannot be fetched or read.
    """
    try:
        pdf_bytes = fetch_bytes(PDF_URL.format(arxiv_id=arxiv_id), max_attempts=max_attempts)
    except Exception as e:
        logging.error(f"Failed to download {arxiv_id}: {e}")
        return ""

    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            return "".join(page.get_text() for page in doc)
    except Exception as e:
        logging.error(f"Error extracting text from {arxiv_id}: {e}")
        return ""
