from locai_gateway.audit import AuditChain, GENESIS_HASH


def test_first_event_chains_from_genesis(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    ev = chain.record(action_type="MODEL_INVOCATION", model="gpt-4o-mini")
    assert ev.prev_hash == GENESIS_HASH
    assert len(ev.event_hash) == 64


def test_chain_verifies_intact_across_many_events(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    for i in range(10):
        chain.record(action_type="MODEL_INVOCATION", model="gpt-4o-mini", prompt_tokens=i)
    result = chain.verify()
    assert result["chain_intact"] is True
    assert result["total_events"] == 10


def test_tampering_breaks_the_chain(tmp_path):
    db_path = str(tmp_path / "a.db")
    chain = AuditChain(db_path)
    chain.record(action_type="MODEL_INVOCATION", model="gpt-4o-mini", prompt_tokens=10)
    chain.record(action_type="MODEL_INVOCATION", model="gpt-4o-mini", prompt_tokens=20)

    chain._conn.execute("UPDATE audit_events SET prompt_tokens = 999 WHERE seq = 1")
    chain._conn.commit()

    result = chain.verify()
    assert result["chain_intact"] is False
    assert result["first_broken_seq"] == 1


def test_stats_sum_only_model_invocations(tmp_path):
    chain = AuditChain(str(tmp_path / "a.db"))
    chain.record(action_type="POLICY_DECISION", policy_decision="deny")
    chain.record(action_type="MODEL_INVOCATION", prompt_tokens=5, completion_tokens=3)
    stats = chain.stats()
    assert stats["model_invocations"] == 1
    assert stats["total_tokens"] == 8
