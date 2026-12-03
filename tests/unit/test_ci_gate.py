def test_deliberately_fails() -> None:
    assert 1 + 1 == 3  # proves CI blocks a red PR; never merge
