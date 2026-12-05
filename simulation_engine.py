"""Digital-twin recovery simulation sandbox with Human-in-the-Loop gating."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any


STRATEGY_CATALOG = [
    {
        "strategy_id": "graceful_pod_restart",
        "name": "Graceful Rolling Pod Restart",
        "category": "Memory & Process Hygiene",
        "description": "Drains active requests from degraded pods, recycles heap memory via rolling restart, and verifies readiness probes.",
        "base_recovery_sec": 42,
        "base_overhead_pct": 14.0,
        "base_availability_impact_pct": 1.2,
        "best_for": {"memory_leak", "SILENT_MEMORY_CREEP", "cascade_failure"},
        "steps": [
            "[SIMULATED] Mark target pod readiness probe OUT_OF_SERVICE",
            "[SIMULATED] Drain in-flight HTTP/gRPC requests (15s grace window)",
            "[SIMULATED] Rolling-restart worker containers to reclaim leaked heap",
            "[SIMULATED] Validate memory baseline <= 48% before rejoining load balancer",
        ],
    },
    {
        "strategy_id": "horizontal_autoscale_drain",
        "name": "Horizontal Auto-Scale + Traffic Drain",
        "category": "Elastic Capacity & Load Shifting",
        "description": "Provisions standby replica pods, shifts ingress traffic away from hot instances, and rebalances worker queues.",
        "base_recovery_sec": 56,
        "base_overhead_pct": 22.0,
        "base_availability_impact_pct": 0.4,
        "best_for": {"cpu_saturation", "CPU_CONTENTION", "cascade_failure", "memory_leak"},
        "steps": [
            "[SIMULATED] Spin up +2 stateless replica pods in secondary availability zone",
            "[SIMULATED] Shift 65% ingress weight to newly warmed healthy replicas",
            "[SIMULATED] Drain saturated worker queue and rebalance thread pools",
            "[SIMULATED] Confirm cluster CPU & latency return within SLA envelope",
        ],
    },
    {
        "strategy_id": "connection_pool_cache_reset",
        "name": "Connection Pool Reset & Cache Flush",
        "category": "Database & State Tier Recovery",
        "description": "Recycles stale PgBouncer/DB pool sockets, purges lock-contended query caches, and re-establishes clean connections.",
        "base_recovery_sec": 26,
        "base_overhead_pct": 9.0,
        "base_availability_impact_pct": 0.8,
        "best_for": {"db_latency_spike", "DB_POOL_EXHAUSTION", "SILENT_LATENCY_DRIFT"},
        "steps": [
            "[SIMULATED] Identify idle/hung transactions holding DB pool leases",
            "[SIMULATED] Flush stale connection pool sockets and L2 query cache",
            "[SIMULATED] Re-warm 24 healthy pooled connections with exponential backoff",
            "[SIMULATED] Verify DB pool utilization < 40% and p95 latency < 65ms",
        ],
    },
    {
        "strategy_id": "circuit_breaker_throttle",
        "name": "Adaptive Circuit Breaker & Shedding",
        "category": "Blast-Radius Containment",
        "description": "Enables adaptive rate-limiting on non-critical endpoints to halt error cascades while core transactions complete.",
        "base_recovery_sec": 19,
        "base_overhead_pct": 5.0,
        "base_availability_impact_pct": 3.8,
        "best_for": {"ERROR_RATE_SURGE", "SILENT_LATENCY_DRIFT", "db_latency_spike"},
        "steps": [
            "[SIMULATED] Engage adaptive token-bucket rate limiter on burst routes",
            "[SIMULATED] Trip circuit breaker for failing downstream dependency calls",
            "[SIMULATED] Serve cached/degraded fallback responses to stop 5xx cascade",
            "[SIMULATED] Gradually probe half-open state as error rate drops < 0.5%",
        ],
    },
]


class SimulationEngine:
    """Digital-twin sandbox that simulates recovery options without touching live infra."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._simulations: dict[str, dict[str, Any]] = {}

    def run_simulation(
        self,
        telemetry: dict[str, Any],
        detection: dict[str, Any],
        prediction: dict[str, Any],
        rca_report: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Simulate all 4 recovery strategies against current state and rank the safest."""
        active_faults = set(telemetry.get("active_faults", []))
        anomaly_codes = {a["anomaly_type"] for a in detection.get("anomalies", [])}
        signals = active_faults | anomaly_codes
        risk_score = float(prediction.get("risk_score", 20))
        severity_factor = 1.0 + (risk_score / 220.0)

        recommended_by_ai = (rca_report or {}).get("recommended_strategy_id")
        strategy_results: list[dict[str, Any]] = []

        cur_cpu = float(telemetry["cpu_percent"])
        cur_mem = float(telemetry["memory_percent"])
        cur_lat = float(telemetry["network_latency_ms"])
        cur_err = float(telemetry["error_rate_percent"])
        cur_pool = float(telemetry["db_pool_utilization_percent"])

        for tpl in STRATEGY_CATALOG:
            sid = tpl["strategy_id"]
            match_count = len(signals & tpl["best_for"])
            ai_bonus = 6.0 if recommended_by_ai == sid else 0.0

            # Compute success probability & safety score
            base_success = 72.0 + match_count * 11.5 + ai_bonus
            if not signals:
                base_success = 92.0 - tpl["base_availability_impact_pct"] * 2.0
            success_prob = round(min(98.5, max(54.0, base_success - max(0.0, risk_score - 75.0) * 0.15)), 1)

            recovery_sec = int(round(tpl["base_recovery_sec"] * severity_factor - match_count * 3))
            recovery_sec = max(12, recovery_sec)

            overhead_pct = round(min(45.0, tpl["base_overhead_pct"] * (1.0 + risk_score / 400.0)), 1)
            availability_impact = round(
                max(0.2, tpl["base_availability_impact_pct"] * (0.85 if match_count > 0 else 1.25)),
                2,
            )

            # Composite safety score favoring high success, minimal downtime impact, and bounded overhead
            safety_score = round(
                min(
                    99.0,
                    max(
                        40.0,
                        success_prob * 0.65
                        + (100.0 - availability_impact * 9.0) * 0.22
                        + (100.0 - overhead_pct * 1.1) * 0.13,
                    ),
                ),
                1,
            )

            # Projected post-recovery telemetry in the digital twin
            eff = 0.88 if match_count > 0 else 0.62
            post_mem = round(max(41.0, cur_mem - (cur_mem - 44.0) * (0.95 if sid == "graceful_pod_restart" else eff)), 1)
            post_cpu = round(max(22.0, cur_cpu - (cur_cpu - 27.0) * (0.95 if sid == "horizontal_autoscale_drain" else eff)), 1)
            post_lat = round(max(36.0, cur_lat - (cur_lat - 42.0) * (0.94 if sid == "connection_pool_cache_reset" else eff)), 1)
            post_err = round(max(0.18, cur_err * (0.06 if match_count > 0 else 0.22)), 2)
            post_pool = round(max(28.0, cur_pool - (cur_pool - 31.0) * (0.95 if sid == "connection_pool_cache_reset" else eff)), 1)

            strategy_results.append(
                {
                    "strategy_id": sid,
                    "name": tpl["name"],
                    "category": tpl["category"],
                    "description": tpl["description"],
                    "simulated_recovery_time_sec": recovery_sec,
                    "resource_overhead_percent": overhead_pct,
                    "availability_impact_percent": availability_impact,
                    "success_probability": success_prob,
                    "safety_score": safety_score,
                    "fit_for_active_anomalies": match_count > 0,
                    "execution_steps": tpl["steps"],
                    "post_recovery_telemetry": {
                        "cpu_percent": post_cpu,
                        "memory_percent": post_mem,
                        "network_latency_ms": post_lat,
                        "error_rate_percent": post_err,
                        "db_pool_utilization_percent": post_pool,
                    },
                    "simulated": True,
                }
            )

        strategy_results.sort(key=lambda s: (-s["safety_score"], -s["success_probability"], s["simulated_recovery_time_sec"]))
        safest = strategy_results[0]
        for idx, item in enumerate(strategy_results):
            item["is_safest_recommended"] = idx == 0

        sim_id = f"SIM-{uuid.uuid4().hex[:8].upper()}"
        record = {
            "simulation_id": sim_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "PENDING_HUMAN_APPROVAL",
            "requires_human_approval": True,
            "recommended_strategy_id": safest["strategy_id"],
            "recommended_strategy_name": safest["name"],
            "baseline_telemetry": {
                "cpu_percent": cur_cpu,
                "memory_percent": cur_mem,
                "network_latency_ms": cur_lat,
                "error_rate_percent": cur_err,
                "db_pool_utilization_percent": cur_pool,
                "server_status": telemetry["server_status"],
            },
            "active_faults": sorted(active_faults),
            "risk_level": prediction.get("risk_level", "LOW"),
            "risk_score": prediction.get("risk_score", 0),
            "strategies": strategy_results,
            "rca_id": (rca_report or {}).get("rca_id"),
            "simulated": True,
        }

        with self._lock:
            self._simulations[sim_id] = record

        return record

    def get_simulation(self, simulation_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._simulations.get(simulation_id)

    def validate_approval(
        self,
        simulation_id: str,
        strategy_id: str,
        operator_confirmed: Any,
        operator_name: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Enforce Human-in-the-Loop approval gate before any simulated recovery executes."""
        if operator_confirmed is not True:
            raise PermissionError(
                "Human-in-the-Loop Approval Gate blocked execution: operator_confirmed must be explicitly true."
            )
        if not isinstance(operator_name, str) or len(operator_name.strip()) < 2:
            raise ValueError("operator_name must be at least 2 characters for audit logging.")

        with self._lock:
            sim = self._simulations.get(simulation_id)
            if not sim:
                raise KeyError(f"Simulation '{simulation_id}' not found. Run /api/simulate-recovery first.")
            if sim["status"] == "APPROVED_EXECUTED":
                raise ValueError(f"Simulation '{simulation_id}' has already been approved and executed.")

            chosen = next((s for s in sim["strategies"] if s["strategy_id"] == strategy_id), None)
            if not chosen:
                raise ValueError(f"Unknown strategy_id '{strategy_id}' for simulation '{simulation_id}'.")

            sim["status"] = "APPROVED_EXECUTED"
            sim["approved_at"] = datetime.now(timezone.utc).isoformat()
            sim["approved_by"] = operator_name.strip()
            sim["approved_strategy_id"] = strategy_id
            return sim, chosen
