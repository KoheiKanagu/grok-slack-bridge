from grok_slack_bridge.chunking import chunk_text


def test_short_text_single_chunk():
    assert chunk_text("hello", 100) == ["hello"]


def test_splits_on_paragraph():
    text = "aaa\n\n" + ("b" * 50) + "\n\n" + ("c" * 50)
    chunks = chunk_text(text, 60)
    assert len(chunks) >= 2
    assert "".join(chunks).replace("\n", "") == text.replace("\n", "")


def test_hard_split_when_no_breaks():
    text = "x" * 100
    chunks = chunk_text(text, 40)
    assert "".join(chunks) == text
    assert all(len(c) <= 40 for c in chunks)
