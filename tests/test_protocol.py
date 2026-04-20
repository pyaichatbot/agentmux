"""Protocol tests — no tmux, no broker needed."""
import pytest
from agentmux.protocol import Message, wrap, extract_all


def test_roundtrip():
    m = Message(kind="task", sender="a", recipient="b", body="hi",
                meta={"k": "v"})
    m2 = Message.from_xml(m.to_xml())
    assert m2.kind == "task"
    assert m2.sender == "a"
    assert m2.recipient == "b"
    assert m2.body == "hi"
    assert m2.meta["k"] == "v"


def test_validate_requires_ref():
    m = Message(kind="ack", sender="a", recipient="b")
    with pytest.raises(ValueError):
        m.validate()


def test_validate_rejects_unknown_kind():
    m = Message(kind="bogus", sender="a", recipient="b")
    with pytest.raises(ValueError):
        m.validate()


def test_ack_links_ref():
    m = Message(kind="task", sender="a", recipient="b", body="do x")
    ack = m.ack()
    assert ack.kind == "ack"
    assert ack.sender == "b"
    assert ack.recipient == "a"
    assert ack.ref_id == m.msg_id


def test_result_and_error():
    m = Message(kind="task", sender="a", recipient="b", body="do x",
                task_id="t1", graph_id="g1")
    res = m.result("output")
    assert res.task_id == "t1"
    assert res.graph_id == "g1"
    err = m.error("boom")
    assert err.ref_id == m.msg_id


def test_extract_from_noisy_buffer():
    m1 = Message(kind="task", sender="a", recipient="b", body="one")
    m2 = Message(kind="result", sender="b", recipient="a",
                 body="two", ref_id=m1.msg_id)
    buf = f"$ ls\nfoo.py\n{wrap(m1)}\njunk\n{wrap(m2)}\n$ "
    msgs = extract_all(buf)
    assert len(msgs) == 2
    assert msgs[0].body == "one"
    assert msgs[1].ref_id == m1.msg_id


def test_malformed_skipped():
    assert extract_all("<<<AGENTMUX\n<bad\nAGENTMUX>>>") == []


def test_deadline_serialized():
    m = Message(kind="task", sender="a", recipient="b", body="x",
                deadline=1234567890.5)
    m2 = Message.from_xml(m.to_xml())
    assert m2.deadline == 1234567890.5
