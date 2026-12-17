
from evaluator import evaluate, percentile


def event(name):

    return {
        "trace_id": name,
        "span_id": "span-001",
    }


def ack(name):

    return {
        **event(name),
        "status": "ACKNOWLEDGED",
        "latency_ms": 10,
    }


def observed(name, copies=1):

    return {
        **event(name),
        "visible_copies": copies,
    }


def test_complete_delivery():

    result = evaluate(
        [event("A"), event("B")],
        [ack("A"), ack("B")],
        [observed("A"), observed("B")],
        {},
    )

    assert result["completeness_pct"] == 100
    assert result["verdict"] == "DELIVERY_PASS"


def test_acknowledged_data_missing():

    result = evaluate(
        [event("A"), event("B")],
        [ack("A"), ack("B")],
        [observed("A")],
        {},
    )

    assert result["missing"] == 1
    assert result["missing_acknowledged"] == 1

    assert result["verdict"] == (
        "DELIVERY_TARGET_NOT_MET"
    )


def test_equal_count_wrong_identities():

    result = evaluate(
        [event("A"), event("B")],
        [ack("A"), ack("B")],
        [observed("A", copies=2)],
        {},
    )

    assert result["missing"] == 1
    assert result["duplicate_visible_copies"] == 1
    assert result["verdict"] == "FAIL"


def test_backend_query_unavailable():

    result = evaluate(
        [event("A")],
        [ack("A")],
        [],
        {"unresolved_query_errors": 1},
    )

    assert result["verdict"] == "INCONCLUSIVE"


def test_unknown_request_actually_delivered():

    result = evaluate(
        [event("A")],
        [{
            **event("A"),
            "status": "UNKNOWN",
            "latency_ms": 5000,
        }],
        [observed("A")],
        {},
    )

    assert result["unknown_outcomes"] == 1
    assert result["observed"] == 1
    assert result["acknowledged"] == 0


def test_percentile():

    assert percentile(
        [10, 20, 30, 40, 50], 50
    ) == 30

    assert percentile(
        [10, 20, 30, 40, 50], 95
    ) == 50

    assert percentile([], 95) is None
