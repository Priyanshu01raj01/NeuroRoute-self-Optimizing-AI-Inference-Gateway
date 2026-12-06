J = {"Content-Type": "application/json"}


def test_health_and_models(client):
    h = client.get("/api/v1/health").json()
    assert h["status"] == "ok" and h["total_models"] == 4
    models = client.get("/api/v1/models").json()["models"]
    assert {m["model_id"] for m in models} == {"NeuroFast", "NeuroBalanced", "NeuroReason", "NeuroCode"}
    m = client.get("/api/v1/models/NeuroCode").json()
    assert m["capabilities"]["coding"] == 0.95 and "health" in m and "learned" in m
    assert client.get("/api/v1/models/nope").status_code == 404


def test_inference_persists_telemetry(client):
    r = client.post("/api/v1/inference", json={"prompt": "What is HTTP?", "allow_exploration": False})
    assert r.status_code == 200
    d = r.json()
    assert d["selected_model"] == "NeuroFast" and d["success"] and d["request_id"].startswith("req_")
    assert d["routing_reason"]["candidates"] and d["latency_ms"] > 0 and d["actual_cost"] > 0
    hist = client.get("/api/v1/routing/history").json()["items"]
    assert hist[0]["request_id"] == d["request_id"]
    detail = client.get(f"/api/v1/routing/{d['request_id']}").json()
    assert detail["explanation"]["selected"] == "NeuroFast"
    m = client.get("/api/v1/metrics").json()
    assert m["total_requests"] == 1 and m["model_distribution"] == {"NeuroFast": 1}
    assert m["cost_saved"] > 0
    opt = client.get("/api/v1/optimization").json()
    assert opt["total_observations"] == 1


def test_failure_simulation_endpoint_and_fallback(client):
    assert client.post("/api/v1/models/NeuroCode/failure", json={"mode": "outage"}).json()["failure_mode"] == "outage"
    d = client.post("/api/v1/inference", json={"prompt": "Write a Python function that detects duplicate values in a list.",
                                               "allow_exploration": False}).json()
    assert d["success"] and d["fallback_used"] and d["selected_model"] != "NeuroCode"
    ev = client.get("/api/v1/events").json()
    assert ev["events"][0]["fallback_used"] and any(m["model_id"] == "NeuroCode" for m in ev["degraded_models"])
    client.post("/api/v1/models/NeuroCode/failure", json={"mode": "none"})
    assert client.get("/api/v1/models/NeuroCode").json()["failure_mode"] == "none"


def test_disable_enable_model(client):
    client.post("/api/v1/models/NeuroFast/disable")
    d = client.post("/api/v1/inference", json={"prompt": "What is HTTP?", "allow_exploration": False}).json()
    assert d["selected_model"] != "NeuroFast"
    fast = next(c for c in d["routing_reason"]["candidates"] if c["model_id"] == "NeuroFast")
    assert fast["excluded_reason"] == "disabled by operator"
    client.post("/api/v1/models/NeuroFast/enable")
    assert client.get("/api/v1/models/NeuroFast").json()["enabled"]


def test_register_and_delete_model(client):
    spec = {"model_id": "EdgeTiny", "capabilities": {"classification": 0.9, "general": 0.6}, "cost_per_1k_input": 0.00005,
            "cost_per_1k_output": 0.0001, "base_latency_ms": 40, "latency_per_output_token_ms": 0.2, "reasoning_strength": 0.3}
    r = client.post("/api/v1/models/register", json=spec)
    assert r.status_code == 201 and r.json()["model_id"] == "EdgeTiny"
    assert len(client.get("/api/v1/models").json()["models"]) == 5
    d = client.post("/api/v1/inference", json={"prompt": "Classify the sentiment of this review: great food",
                                               "allow_exploration": False}).json()
    assert d["selected_model"] == "EdgeTiny"
    assert client.post("/api/v1/models/register", json={**spec, "model_id": "NeuroFast"}).status_code == 409
    assert client.post("/api/v1/models/register", json={**spec, "model_id": "bad id!"}).status_code == 422
    assert client.post("/api/v1/models/register", json={**spec, "model_id": "X", "capabilities": {"telepathy": 1}}).status_code == 422
    assert client.delete("/api/v1/models/EdgeTiny").status_code == 200
    assert client.delete("/api/v1/models/NeuroFast").status_code == 409


def test_simulation_and_benchmark_endpoints(client):
    s = client.post("/api/v1/simulation/run", json={"num_requests": 100, "seed": 1}).json()
    assert s["total_requests"] == 100 and s["recorded"] and len(s["timeline"]) == 10
    m = client.get("/api/v1/metrics", params={"source": "simulation"}).json()
    assert m["total_requests"] == 100
    b = client.post("/api/v1/simulation/benchmark", json={"num_requests": 50, "seed": 2, "static_model": "NeuroBalanced"}).json()
    assert b["static_model"] == "NeuroBalanced" and "adaptive" in b["results"]
    items = client.get("/api/v1/simulation/results").json()["items"]
    assert {i["kind"] for i in items} == {"simulation", "benchmark"}
    # record=false leaves live telemetry untouched
    client.post("/api/v1/simulation/run", json={"num_requests": 20, "seed": 3, "record": False})
    assert client.get("/api/v1/metrics").json()["total_requests"] == 100
    assert client.post("/api/v1/simulation/run", json={"num_requests": 10, "strategy": "static"}).status_code == 422


def test_admin_reset(client):
    client.post("/api/v1/inference", json={"prompt": "What is HTTP?"})
    client.post("/api/v1/admin/reset")
    assert client.get("/api/v1/metrics").json()["total_requests"] == 0
    assert client.get("/api/v1/optimization").json()["total_observations"] == 0


def test_validation_and_safe_errors(client):
    assert client.post("/api/v1/inference", json={"prompt": "   "}).status_code == 422
    assert client.post("/api/v1/inference", json={"prompt": "hi", "mode": "TURBO"}).status_code == 422
    assert client.post("/api/v1/inference", json={"prompt": "hi", "max_latency_ms": -5}).status_code == 422
    r = client.post("/api/v1/inference", json={"prompt": "x" * 70_000})
    assert r.status_code == 413 and r.json()["error"] == "payload_too_large"
    r = client.post("/api/v1/inference", json={"prompt": "hi", "preferred_model": "ghost"})
    assert r.status_code == 422


def test_persistence_survives_restart(settings, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    s = settings.model_copy(update={"database_url": f"sqlite:///{tmp_path}/nr.db"})
    with TestClient(create_app(s)) as c:
        c.post("/api/v1/inference", json={"prompt": "What is HTTP?"})
        c.post("/api/v1/models/NeuroCode/failure", json={"mode": "flaky"})
        c.post("/api/v1/models/register", json={"model_id": "Persisted", "capabilities": {"general": 0.7}})
    with TestClient(create_app(s)) as c:
        assert c.get("/api/v1/metrics").json()["total_requests"] == 1
        assert c.get("/api/v1/optimization").json()["total_observations"] == 1
        assert c.get("/api/v1/models/NeuroCode").json()["failure_mode"] == "flaky"
        assert c.get("/api/v1/models/Persisted").status_code == 200


def test_rate_limit(settings):
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(settings.model_copy(update={"rate_limit_per_minute": 5}))) as c:
        codes = [c.get("/api/v1/health").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[-1] == 429
