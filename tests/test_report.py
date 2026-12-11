from report import render_html, render_text, subject_line


def test_html_escapes_and_links():
    paper = {"arxiv_id": "2612.00001v1", "title": "A <b>bold</b> & claim", "authors": "A, B, C, D",
             "score": 9, "reason": "core", "watched": False}
    summary = {"tldr": "x < y", "key_number": "", "why_it_matters": "w", "methods": "", "findings": ["f"], "caveats": ""}
    html = render_html("Fri", 10, [(paper, summary)], [])
    assert "A &lt;b&gt;bold&lt;/b&gt; &amp; claim" in html
    assert "x &lt; y" in html
    assert "https://arxiv.org/pdf/2612.00001" in html
    assert "A, B, C et al." in html
    assert "<b>Key number</b>" not in html  # empty fields are left out


def test_watchlist_star_and_error_card():
    paper = {"arxiv_id": "1", "title": "T", "authors": "", "score": 2, "reason": "Watchlist: X.", "watched": True}
    html = render_html("Fri", 1, [(paper, {"error": "Could not generate a summary."})], [])
    assert "★" in html and "Could not generate a summary." in html
    assert "1 from your watchlist" in html


def test_text_and_subject():
    p = {"arxiv_id": "2", "title": "T2", "score": 5, "reason": "r"}
    assert "(5) T2 https://arxiv.org/abs/2" in render_text("Fri", 3, [], [p])
    assert subject_line("Fri Dec 11", 2, 3, 133) == "astro-ph Fri Dec 11: 2 to read, 3 to skim (of 133)"
