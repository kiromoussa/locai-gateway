from locai_gateway.audit import AuditChain


def test_touch_accumulates_turns_and_tokens(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    store = chain.session_store()

    s1 = store.touch("sess-1", tokens_used=100, max_turns=0, max_tokens=0)
    assert s1.turn_count == 1
    assert s1.total_tokens == 100
    assert s1.boundary_reached is False

    s2 = store.touch("sess-1", tokens_used=50, max_turns=0, max_tokens=0)
    assert s2.turn_count == 2
    assert s2.total_tokens == 150


def test_boundary_reached_on_max_turns(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    store = chain.session_store()

    store.touch("sess-1", tokens_used=1, max_turns=2, max_tokens=0)
    s2 = store.touch("sess-1", tokens_used=1, max_turns=2, max_tokens=0)
    assert s2.boundary_reached is True


def test_boundary_reached_on_max_tokens(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    store = chain.session_store()

    s = store.touch("sess-1", tokens_used=5000, max_turns=0, max_tokens=1000)
    assert s.boundary_reached is True


def test_boundary_sticky_once_reached(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    store = chain.session_store()

    store.touch("sess-1", tokens_used=1, max_turns=1, max_tokens=0)
    s2 = store.touch("sess-1", tokens_used=1, max_turns=1, max_tokens=0)
    assert s2.boundary_reached is True
