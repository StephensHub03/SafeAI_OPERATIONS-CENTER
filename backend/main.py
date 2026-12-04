from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

DATA_PATH = Path(os.getenv("DATA_PATH", Path(__file__).resolve().parents[1] / "service-usage.json"))


def normalize_service(value: str) -> str:
    return value.strip().lower()


def load_records(path: Path = DATA_PATH) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read usage dataset: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError("Usage dataset must be a JSON array")
    required = {"date", "service", "region", "requests", "errors", "p95_ms", "cost_usd"}
    for i, row in enumerate(data):
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError(f"Record {i} is missing required fields")
        try:
            date.fromisoformat(row["date"])
            if not isinstance(row["service"], str) or not row["service"].strip(): raise ValueError()
            for field in ("requests", "errors"):
                if isinstance(row[field], bool) or not isinstance(row[field], (int, float)) or row[field] < 0: raise ValueError()
            if row["p95_ms"] is not None and (isinstance(row["p95_ms"], bool) or not isinstance(row["p95_ms"], (int, float)) or row["p95_ms"] < 0): raise ValueError()
            if isinstance(row["cost_usd"], bool) or not isinstance(row["cost_usd"], (int, float)): raise ValueError()
        except (ValueError, TypeError):
            raise ValueError(f"Record {i} has invalid field values")
    return data


def quality_report(records: list[dict[str, Any]], reference_records: list[dict[str, Any]] | None = None,
                   service: str | None = None, search: str | None = None,
                   start: str | None = None, end: str | None = None) -> dict[str, Any]:
    reference_records = reference_records or records
    fingerprints = Counter((r["date"], normalize_service(r["service"]), r["region"], r["requests"], r["errors"], r["p95_ms"], r["cost_usd"]) for r in records)
    duplicates = []
    seen = Counter()
    for r in records:
        key = (r["date"], normalize_service(r["service"]), r["region"], r["requests"], r["errors"], r["p95_ms"], r["cost_usd"])
        seen[key] += 1
        if fingerprints[key] > 1 and seen[key] == 1:
            duplicates.append({"date": r["date"], "service": normalize_service(r["service"]), "count": fingerprints[key]})
    normalized_service_filter = normalize_service(service) if service else None
    normalized_search = normalize_service(search) if search else None
    services = sorted({normalize_service(r["service"]) for r in reference_records
                       if (not normalized_service_filter or normalize_service(r["service"]) == normalized_service_filter)
                       and (not normalized_search or normalized_search in normalize_service(r["service"]))})
    days = sorted({r["date"] for r in reference_records if (not start or r["date"] >= start) and (not end or r["date"] <= end)})
    present = {(r["date"], normalize_service(r["service"])) for r in records}
    missing = [{"date": d, "service": s} for d in days for s in services if (d, s) not in present]
    return {
        "raw_record_count": len(records), "deduplicated_record_count": len(records) - sum(n - 1 for n in fingerprints.values()),
        "duplicate_records": duplicates,
        "service_name_variants": {s: sorted({r["service"] for r in records if normalize_service(r["service"]) == s}) for s in services if len({r["service"] for r in records if normalize_service(r["service"]) == s}) > 1},
        "missing_latency_records": [{"date": r["date"], "service": normalize_service(r["service"])} for r in records if r["p95_ms"] is None],
        "negative_cost_records": [{"date": r["date"], "service": normalize_service(r["service"]), "cost_usd": r["cost_usd"]} for r in records if r["cost_usd"] < 0],
        "missing_daily_records": missing,
        "suspicious_records": [{"date": r["date"], "service": normalize_service(r["service"]), "requests": r["requests"], "reason": "Request volume is over 5x the service's median daily volume"} for r in reference_records
                               if (not normalized_service_filter or normalize_service(r["service"]) == normalized_service_filter)
                               and (not normalized_search or normalized_search in normalize_service(r["service"]))
                               and (not start or r["date"] >= start) and (not end or r["date"] <= end)
                               and r["requests"] > 5 * _median([x["requests"] for x in reference_records if normalize_service(x["service"]) == normalize_service(r["service"]) and x["date"] != r["date"]])],
    }


def _median(values: list[float]) -> float:
    values = sorted(values)
    if not values: return 0
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def filter_records(records: list[dict[str, Any]], service: str | None = None, start: str | None = None, end: str | None = None, search: str | None = None) -> list[dict[str, Any]]:
    normalized = normalize_service(service) if service else None
    normalized_search = normalize_service(search) if search else None
    if start:
        try: date.fromisoformat(start)
        except ValueError: raise ValueError("start must be an ISO date (YYYY-MM-DD)")
    if end:
        try: date.fromisoformat(end)
        except ValueError: raise ValueError("end must be an ISO date (YYYY-MM-DD)")
    if start and end and start > end: raise ValueError("start must be on or before end")
    return [r for r in records if (not normalized or normalize_service(r["service"]) == normalized) and (not normalized_search or normalized_search in normalize_service(r["service"])) and (not start or r["date"] >= start) and (not end or r["date"] <= end)]


def aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    requests = sum(r["requests"] for r in records)
    errors = sum(r["errors"] for r in records)
    return {"requests": requests, "errors": errors, "error_rate": errors / requests if requests else 0,
            "cost_usd": round(sum(r["cost_usd"] for r in records), 2),
            "average_p95_ms": round(sum(r["p95_ms"] for r in records if r["p95_ms"] is not None) / sum(r["p95_ms"] is not None for r in records), 2) if any(r["p95_ms"] is not None for r in records) else None,
            "raw_record_count": len(records)}


def deduplicate_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique = []
    seen = set()
    for row in records:
        key = (row["date"], normalize_service(row["service"]), row["region"], row["requests"], row["errors"], row["p95_ms"], row["cost_usd"])
        if key not in seen:
            unique.append(row)
            seen.add(key)
    return unique


def build_summary(records: list[dict[str, Any]], data_quality: dict[str, Any] | None = None) -> dict[str, Any]:
    # Exact repeated records count once in operational metrics; raw counts and duplicates remain visible.
    unique = deduplicate_records(records)
    daily: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in unique: daily[r["date"]].append(r)
    daily_usage = [{"date": d, **aggregate(rows)} for d, rows in sorted(daily.items())]
    return {**aggregate(unique), "raw_record_count": len(records), "deduplicated_record_count": len(unique), "daily": daily_usage, "data_quality": data_quality or quality_report(records)}


def service_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in deduplicate_records(records):
        groups[normalize_service(r["service"])].append(r)
    return [{"service": name, "region": Counter(r["region"] for r in rows).most_common(1)[0][0], **aggregate(rows)} for name, rows in sorted(groups.items())]


def build_insights(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    daily: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in deduplicate_records(records): daily[(normalize_service(r["service"]), r["date"])].append(r)
    services = sorted({key[0] for key in daily}); dates = sorted({key[1] for key in daily})
    alerts = []
    for service in services:
        points = [(d, aggregate(daily[(service, d)])) for d in dates if (service, d) in daily]
        # Compare last 7 observed days to preceding 7. Alert thresholds are explicit relative-change rules.
        for metric, label, threshold in (("error_rate", "Error rate", 0.25), ("average_p95_ms", "p95 latency", 0.25)):
            if len(points) < 4: continue
            split = max(1, len(points) // 2); old, new = points[:split], points[split:]
            oldvals = [v[metric] for _, v in old if v[metric] is not None]; newvals = [v[metric] for _, v in new if v[metric] is not None]
            if not oldvals or not newvals: continue
            before, after = sum(oldvals) / len(oldvals), sum(newvals) / len(newvals)
            change = (after - before) / before if before else 0
            if change >= threshold:
                alerts.append({"service": service, "metric": label, "change_percent": round(change * 100, 1), "before": round(before * 100, 4) if metric == "error_rate" else round(before, 1), "after": round(after * 100, 4) if metric == "error_rate" else round(after, 1), "unit": "%" if metric == "error_rate" else "ms", "date_range": f"{old[0][0]} – {new[-1][0]}", "rule": f"At least {threshold:.0%} increase comparing first and second halves of selected period"})
        for d, value in points:
            if value["error_rate"] >= 0.01:
                alerts.append({"service": service, "metric": "High request failures", "change_percent": None, "before": None, "after": round(value["error_rate"] * 100, 3), "unit": "%", "date_range": d, "rule": "Daily error rate is at least 1% of requests"})
    return alerts


app = FastAPI(title="SafeAI Operations Intelligence API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://safeai-operations-center.onrender.com",
], allow_methods=["*"], allow_headers=["*"])


def _records():
    try: return load_records()
    except ValueError as exc: raise HTTPException(status_code=500, detail=str(exc))


def _filters(service, start, end, search=None):
    try: return filter_records(_records(), service, start, end, search)
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/health")
def health(): return {"status": "ok", "dataset": DATA_PATH.name}


@app.get("/api/usage")
def usage(service: str | None = None, start: str | None = None, end: str | None = None, search: str | None = None):
    all_rows = _records()
    try: rows = filter_records(all_rows, service, start, end, search)
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc))
    quality = quality_report(rows, all_rows, service, search, start, end)
    return {"records": rows, "count": len(rows), "raw_record_count": len(rows), "deduplicated_record_count": build_summary(rows)["deduplicated_record_count"], "data_quality": quality}


@app.get("/api/summary")
def summary(service: str | None = None, start: str | None = None, end: str | None = None, search: str | None = None):
    all_rows = _records()
    try: rows = filter_records(all_rows, service, start, end, search)
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc))
    quality = quality_report(rows, all_rows, service, search, start, end)
    return {**build_summary(rows, quality), "insights": build_insights(rows)}


@app.get("/api/services")
def services(service: str | None = None, start: str | None = None, end: str | None = None, search: str | None = None):
    return {"services": service_rows(_filters(service, start, end, search))}
