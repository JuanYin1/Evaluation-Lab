import json
import urllib.request


AGENT_URL = "http://127.0.0.1:8002"


def execute_agent(mode):
    request = urllib.request.Request(
        f"{AGENT_URL}/run/{mode}",
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def evaluate(result, expected_answer):
    return {
        "run_id": result["run_id"],
        "expected": expected_answer,
        "actual": result["answer"],
        "operational_status": result["status"],
        "verdict": (
            "PASS"
            if result["answer"] == expected_answer
            else "FAIL"
        ),
    }


if __name__ == "__main__":

    test_cases = [
        {"mode": "success", "expected": 42},
        {"mode": "wrong", "expected": 42},
    ]

    results = []

    for case in test_cases:
        actual = execute_agent(case["mode"])

        result = evaluate(
            actual,
            case["expected"],
        )

        results.append(result)

        print(json.dumps(result, indent=2))

    passed = sum(
        result["verdict"] == "PASS"
        for result in results
    )

    print({
        "total": len(results),
        "passed": passed,
        "correctness_rate": passed / len(results),
    })