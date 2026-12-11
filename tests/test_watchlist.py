from watchlist import load_watchlist, watched_names


def test_load_watchlist_skips_comments(tmp_path):
    path = tmp_path / "w.txt"
    path.write_text("# header\nAlex G. Kim\n\n  # Eric V. Linder\nDESI Collaboration  # note\n")
    assert load_watchlist(str(path)) == ["Alex G. Kim", "DESI Collaboration"]


def test_load_watchlist_missing_file(tmp_path):
    assert load_watchlist(str(tmp_path / "none.txt")) == []


def test_watched_names_whole_words_case_insensitive():
    paper = {"authors": "Sangwoo Park, alex g. kim, Eric V. Linder"}
    assert watched_names(paper, ["Alex G. Kim", "Linder", "Eric V. Lind"]) == ["Alex G. Kim", "Linder"]
    assert watched_names({"authors": "Alex G. Kimura"}, ["Alex G. Kim"]) == []
