from rag.ingest import split


def test_split_keeps_everything():
    assert "".join(split("a" * 2500)) == "a" * 2500
