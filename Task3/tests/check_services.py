import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]


def wait_for(url: str, timeout_seconds: int = 10) -> None:
    deadline = time.time() + timeout_seconds
    last_error = None
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1) as response:
                if response.status < 500:
                    return
        except (URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
        time.sleep(0.2)
    raise RuntimeError(f"Service did not start at {url}: {last_error}")


def wait_for_502(url: str, timeout_seconds: int = 10) -> dict:
    deadline = time.time() + timeout_seconds
    last_error = None
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1) as response:
                raise AssertionError(f"Expected HTTP 502, got {response.status}")
        except HTTPError as exc:
            if exc.code == 502:
                return json.loads(exc.read().decode("utf-8"))
            raise
        except (URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
        time.sleep(0.2)
    raise RuntimeError(f"Service did not return 502 at {url}: {last_error}")


def start_service(path: Path, port: int, extra_env: dict[str, str]) -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        {
            "PORT": str(port),
            "OTEL_TRACES_EXPORTER": "none",
            "PYTHONUNBUFFERED": "1",
        }
    )
    env.update(extra_env)
    return subprocess.Popen(
        [sys.executable, "app.py"],
        cwd=path,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def stop_service(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> None:
    run_success_scenario()
    run_dependency_failure_scenario()


def run_success_scenario() -> None:
    service_b = start_service(
        ROOT / "services" / "service-b",
        18081,
        {"SERVICE_NAME": "service-b"},
    )
    service_a = None

    try:
        wait_for("http://localhost:18081")
        service_a = start_service(
            ROOT / "services" / "service-a",
            18080,
            {
                "SERVICE_NAME": "service-a",
                "SERVICE_B_URL": "http://localhost:18081",
            },
        )
        wait_for("http://localhost:18080")

        request = Request(
            "http://localhost:18080?order_id=order-check-1",
            headers={"X-Order-Source": "local-check"},
        )
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))

        assert payload["service"] == "service-a"
        assert payload["order_id"] == "order-check-1"
        assert payload["service_b"]["service"] == "service-b"
        assert payload["service_b"]["order_id"] == "order-check-1"
        assert payload["trace_id"] == payload["service_b"]["trace_id"]
        assert payload["traceparent_sent"].startswith(f"00-{payload['trace_id']}-")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    finally:
        if service_a is not None:
            stop_service(service_a)
        stop_service(service_b)


def run_dependency_failure_scenario() -> None:
    service_a = start_service(
        ROOT / "services" / "service-a",
        18082,
        {
            "SERVICE_NAME": "service-a",
            "SERVICE_B_URL": "http://localhost:19099",
        },
    )

    try:
        payload = wait_for_502("http://localhost:18082", timeout_seconds=10)
        assert payload["service"] == "service-a"
        assert payload["error"]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    finally:
        stop_service(service_a)


if __name__ == "__main__":
    main()
