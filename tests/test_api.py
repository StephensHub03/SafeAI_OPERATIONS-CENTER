import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import aggregate, app, build_insights, build_summary, filter_records, load_records, normalize_service, quality_report

client = TestClient(app)
DATA = Path(__file__).resolve().parents[1] / "service-usage.json"


def test_health_and_api_shapes():
    assert client.get("/api/health").json()["status"] == "ok"
    summary = client.get("/api/summary").json()
    assert summary["raw_record_count"] == 241
    assert summary["deduplicated_record_count"] == 240
    assert summary["requests"] > 0 and summary["data_quality"]["duplicate_records"]
    assert summary["requests"] == 44_817_354
    assert summary["errors"] == 168_255
    assert summary["error_rate"] == summary["errors"] / summary["requests"]
    assert summary["cost_usd"] == 16_730.00
    assert len(client.get("/api/services").json()["services"]) == 8
    service_rows = client.get("/api/services").json()["services"]
    assert sum(row["requests"] for row in service_rows) == summary["requests"]
    assert sum(row["errors"] for row in service_rows) == summary["errors"]
    assert round(sum(row["cost_usd"] for row in service_rows), 2) == summary["cost_usd"]
    assert client.get("/api/usage").json()["count"] == 241


def test_deployed_frontend_origin_is_allowed_by_cors():
    origin = "https://safeai-operations-center.onrender.com"
    response = client.options("/api/summary", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_service_normalization_and_filtering():
    assert normalize_service(" Payments-API ") == "payments-api"
    records = load_records()
    filtered = filter_records(records, "Payments-API", "2026-10-19", "2026-10-19")
    assert len(filtered) == 2
    assert {r["service"] for r in filtered} == {"payments-api", "Payments-API"}
    assert client.get("/api/summary", params={"start": "2026-10-30", "end": "2026-10-01"}).status_code == 400
    assert client.get("/api/usage", params={"search": "pay", "start": "2026-10-19", "end": "2026-10-19"}).json()["count"] == 2
    assert len(client.get("/api/services", params={"search": "pay"}).json()["services"]) == 1


def test_duplicates_null_latency_negative_cost_and_missing_day():
    records = load_records()
    quality = quality_report(records)
    assert quality["duplicate_records"] == [{"date": "2026-10-12", "service": "payments-api", "count": 2}]
    assert quality["missing_latency_records"]
    assert quality["negative_cost_records"][0]["date"] == "2026-10-09"
    assert {"date": "2026-10-19", "service": "web-gateway"} in quality["missing_daily_records"]
    media = next(r for r in records if r["service"] == "media-resize" and r["p95_ms"] is None)
    assert aggregate([media])["average_p95_ms"] is None
    assert quality["service_name_variants"]["payments-api"] == ["Payments-API", "payments-api"]
    assert any(x["date"] == "2026-10-19" and x["service"] == "payments-api" for x in quality["suspicious_records"])


def test_deduplication_does_not_mutate_source_and_metrics_filter():
    records = load_records()
    original = json.loads(DATA.read_text())
    result = build_summary(records)
    assert DATA.read_text() == json.dumps(original, indent=2) + "\n" or json.loads(DATA.read_text()) == original
    assert result["requests"] < aggregate(records)["requests"]
    filtered = client.get("/api/services", params={"service": "payments-api", "start": "2026-10-12", "end": "2026-10-12"}).json()["services"]
    assert len(filtered) == 1 and filtered[0]["requests"] == 92895


def test_quality_flags_remain_visible_for_filtered_empty_service_day():
    result = client.get("/api/summary", params={"service": "web-gateway", "start": "2026-10-19", "end": "2026-10-19"})
    assert result.status_code == 200
    body = result.json()
    assert body["requests"] == 0
    assert {"date": "2026-10-19", "service": "web-gateway"} in body["data_quality"]["missing_daily_records"]

    suspicious = client.get("/api/summary", params={"service": "payments-api", "start": "2026-10-19", "end": "2026-10-19"}).json()
    assert any(issue["date"] == "2026-10-19" for issue in suspicious["data_quality"]["suspicious_records"])


def test_invalid_dataset_values_fail_clearly(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('[{"date":"bad","service":"x"}]')
    try:
        load_records(path)
        assert False, "Expected invalid input to fail"
    except ValueError as exc:
        assert "missing required fields" in str(exc)

