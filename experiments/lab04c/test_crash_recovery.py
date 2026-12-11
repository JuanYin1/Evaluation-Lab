
import json
import signal
import subprocess
import sys

from pathlib import Path

import pytest


WORKER = Path(__file__).with_name(
    "crash_worker.py"
)


def run_worker(
    directory,
    action,
    fault="none",
    idempotent=False,
    expect_crash=False,
):

    command = [
        sys.executable,
        str(WORKER),
        action,
        "--directory",
        str(directory),
        "--fault",
        fault,
    ]

    if idempotent:
        command.append("--idempotent")

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=15,
    )

    expected = (
        -signal.SIGKILL
        if expect_crash
        else 0
    )

    assert result.returncode == expected, (
        result.stdout + result.stderr
    )

    return result.stdout


def inspect(directory):

    output = run_worker(
        directory,
        "inspect",
    )

    return json.loads(output)


def test_crash_before_commit(tmp_path):

    run_worker(
        tmp_path,
        "enqueue",
        fault="before_commit",
        expect_crash=True,
    )

    evidence = inspect(tmp_path)

    assert evidence["queue"] == []


def test_crash_after_enqueue(tmp_path):

    run_worker(
        tmp_path,
        "enqueue",
        fault="after_enqueue",
        expect_crash=True,
    )

    evidence = inspect(tmp_path)

    assert len(evidence["queue"]) == 1

    assert (
        evidence["queue"][0]["state"]
        == "PENDING"
    )

    # Retry enqueue using the same ID.
    run_worker(tmp_path, "enqueue")

    evidence = inspect(tmp_path)

    assert len(evidence["queue"]) == 1


def test_crash_after_claim(tmp_path):

    run_worker(tmp_path, "enqueue")

    run_worker(
        tmp_path,
        "consume",
        fault="after_claim",
        expect_crash=True,
    )

    evidence = inspect(tmp_path)

    assert (
        evidence["queue"][0]["state"]
        == "IN_FLIGHT"
    )

    assert (
        evidence["backend"]["ordinary_effects"]
        == {}
    )

    run_worker(tmp_path, "recover")
    run_worker(tmp_path, "consume")

    evidence = inspect(tmp_path)

    assert (
        evidence["queue"][0]["state"]
        == "ACKNOWLEDGED"
    )

    assert (
        evidence["queue"][0]["attempts"] == 2
    )

    assert (
        evidence["backend"]["ordinary_effects"]
        == {"event-001": 1}
    )


@pytest.mark.parametrize(
    "idempotent,expected_effects",
    [
        (False, 2),
        (True, 1),
    ],
)
def test_crash_after_delivery(
    tmp_path,
    idempotent,
    expected_effects,
):

    run_worker(tmp_path, "enqueue")

    run_worker(
        tmp_path,
        "consume",
        fault="after_delivery",
        idempotent=idempotent,
        expect_crash=True,
    )

    evidence = inspect(tmp_path)

    assert (
        evidence["queue"][0]["state"]
        == "IN_FLIGHT"
    )

    run_worker(tmp_path, "recover")

    run_worker(
        tmp_path,
        "consume",
        idempotent=idempotent,
    )

    evidence = inspect(tmp_path)

    key = (
        "idempotent_effects"
        if idempotent
        else "ordinary_effects"
    )

    assert (
        evidence["backend"][key]
        == {"event-001": expected_effects}
    )

    assert (
        evidence["queue"][0]["state"]
        == "ACKNOWLEDGED"
    )


def test_crash_after_ack(tmp_path):

    run_worker(tmp_path, "enqueue")

    run_worker(
        tmp_path,
        "consume",
        fault="after_ack",
        expect_crash=True,
    )

    run_worker(tmp_path, "recover")
    run_worker(tmp_path, "consume")

    evidence = inspect(tmp_path)

    assert (
        evidence["queue"][0]["state"]
        == "ACKNOWLEDGED"
    )

    assert (
        evidence["queue"][0]["attempts"] == 1
    )

    assert (
        evidence["backend"]["ordinary_effects"]
        == {"event-001": 1}
    )
