from app.bot.helpers import split_message


def test_split_message_prefers_line_breaks() -> None:
    text = "\n".join(f"line {i:02d}" for i in range(10))  # 10 lines x 7 chars
    chunks = split_message(text, chunk_size=20)
    assert all(len(chunk) <= 20 for chunk in chunks)
    assert "\n".join(chunks) == text
    assert all(chunk.startswith("line") for chunk in chunks)


def test_split_message_hard_cuts_long_lines() -> None:
    chunks = split_message("x" * 45, chunk_size=20)
    assert [len(c) for c in chunks] == [20, 20, 5]


def test_split_message_short_text_is_one_chunk() -> None:
    assert split_message("hi") == ["hi"]
    assert split_message("") == []
