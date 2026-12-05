"""Simulated live cloud infrastructure telemetry & fault-injection engine."""

from __future__ import annotations

import math
import random
import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

SUPPORTED_FAULTS = {
    "memory_leak": {
        "label": "Silent Memory Leak",
        "description": "Gradual unmanaged heap growth causing GC pressure and latency drift before OOM.",
    },
    "db_latency_spike": {
        "label": "DB Latency & Pool Spike",
        "description": "Database connection pool saturation driving query timeouts and 5xx errors.",
    },
    "cpu_saturation": {
        "label": "CPU Thread Contention",
        "description": "Runaway compute loop saturating worker cores and queuing incoming requests.",
    },
    "cascade_failure": {
        "label": "Multi-Vector Cascade",
        "description": "Combined memory creep, DB latency surge, and elevated error propagation.",
    },
}


class MonitoringEngine:
    """Thread-safe [SIMULATED] telemetry generator with interactive fault injection."""

    def __init__(self, history_limit: int = 120, seed: int = 42) -> None:
        self._lock = threading.RLock()
        self._rng = random.Random(seed)
        self._history_limit = max(30, history_limit)
        self._history: deque[dict[str, Any]] = deque(maxlen=self._history_limit)
        self._active_faults: dict[str, int] = {}
        self._tick = 0
        self._base_time = datetime.now(timezone.utc) - timedelta(seconds=30 * 5)

        # Baseline state variables
        self._cpu = 28.0
        self._memory = 44.0
        self._latency = 42.0
        self._error_rate = 0.25
        self._db_pool = 32.0
        self._rps = 420.0

        self._seed_initial_baseline(30)

    def _seed_initial_baseline(self, count: int) -> None:
        for idx in range(count):
            ts = self._base_time + timedelta(seconds=idx * 5)
            self._generate_sample(timestamp=ts)

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    def _compute_db_status(self, pool_pct: float, latency_ms: float) -> str:
        if pool_pct >= 92.0 or latency_ms >= 550.0:
            return "TIMEOUT"
        if pool_pct >= 78.0 or latency_ms >= 260.0:
            return "POOL_SATURATED"
        if pool_pct >= 62.0 or latency_ms >= 140.0:
            return "DEGRADED"
        return "CONNECTED"

    def _compute_server_status(
        self, cpu: float, mem: float, err: float, latency: float
    ) -> str:
        if mem >= 90.0 or cpu >= 92.0 or err >= 8.0 or latency >= 500.0:
            return "CRITICAL"
        if mem >= 76.0 or cpu >= 78.0 or err >= 3.0 or latency >= 220.0:
            return "DEGRADED"
        if mem >= 64.0 or cpu >= 65.0 or err >= 1.2 or latency >= 115.0:
            return "WARNING"
        return "HEALTHY"

    def _build_node_breakdown(
        self, cpu: float, mem: float, latency: float, err: float, db_status: str
    ) -> list[dict[str, Any]]:
        nodes = [
            {
                "node_id": "prod-api-cluster-01",
                "role": "API Ingress",
                "cpu_percent": round(self._clamp(cpu + self._rng.uniform(-2.5, 3.0), 5.0, 99.5), 1),
                "memory_percent": round(self._clamp(mem + self._rng.uniform(-1.5, 2.5), 10.0, 99.5), 1),
                "latency_ms": round(self._clamp(latency * 0.92, 12.0, 1500.0), 1),
                "error_rate_percent": round(self._clamp(err, 0.0, 50.0), 2),
            },
            {
                "node_id": "auth-gateway-02",
                "role": "Identity & Token Mesh",
                "cpu_percent": round(self._clamp(cpu * 0.85 + self._rng.uniform(-2.0, 2.0), 5.0, 99.5), 1),
                "memory_percent": round(self._clamp(mem * 0.88 + self._rng.uniform(-2.0, 2.0), 10.0, 99.5), 1),
                "latency_ms": round(self._clamp(latency * 0.78, 10.0, 1500.0), 1),
                "error_rate_percent": round(self._clamp(err * 0.65, 0.0, 50.0), 2),
            },
            {
                "node_id": "checkout-worker-03",
                "role": "Async Order Worker",
                "cpu_percent": round(self._clamp(cpu * 1.06 + self._rng.uniform(-1.5, 3.5), 5.0, 99.5), 1),
                "memory_percent": round(self._clamp(mem * 1.05 + self._rng.uniform(-1.0, 3.0), 10.0, 99.5), 1),
                "latency_ms": round(self._clamp(latency * 1.12, 15.0, 1600.0), 1),
                "error_rate_percent": round(self._clamp(err * 1.15, 0.0, 50.0), 2),
            },
            {
                "node_id": "primary-pg-db-01",
                "role": "Cloud SQL / Primary DB",
                "cpu_percent": round(self._clamp(cpu * 0.9 + (self._db_pool - 32.0) * 0.45, 8.0, 99.5), 1),
                "memory_percent": round(self._clamp(mem * 0.82 + (self._db_pool - 32.0) * 0.25, 15.0, 99.5), 1),
                "latency_ms": round(self._clamp(latency * 1.25, 8.0, 1800.0), 1),
                "error_rate_percent": round(self._clamp(err * (1.2 if db_status != "CONNECTED" else 0.3), 0.0, 50.0), 2),
            },
        ]
        for node in nodes:
            node["status"] = self._compute_server_status(
                node["cpu_percent"],
                node["memory_percent"],
                node["error_rate_percent"],
                node["latency_ms"],
            )
            node["simulated"] = True
        return nodes

    def _generate_sample(self, timestamp: datetime | None = None) -> dict[str, Any]:
        self._tick += 1
        ts = timestamp or datetime.now(timezone.utc)
        wave = math.sin(self._tick / 6.0) * 1.8

        # Mean-reverting healthy baseline targets
        target_cpu = 29.0 + wave + self._rng.uniform(-2.2, 2.2)
        target_mem = 44.5 + math.cos(self._tick / 9.0) * 1.1 + self._rng.uniform(-0.8, 0.8)
        target_lat = 43.0 + wave * 1.4 + self._rng.uniform(-3.0, 3.0)
        target_err = 0.28 + self._rng.uniform(-0.08, 0.12)
        target_pool = 33.0 + wave * 1.2 + self._rng.uniform(-1.5, 1.5)
        target_rps = 425.0 + math.sin(self._tick / 5.0) * 28.0 + self._rng.uniform(-12.0, 12.0)

        # Gentle reversion when no faults are active
        if not self._active_faults:
            self._cpu += (target_cpu - self._cpu) * 0.35
            self._memory += (target_mem - self._memory) * 0.30
            self._latency += (target_lat - self._latency) * 0.38
            self._error_rate += (target_err - self._error_rate) * 0.42
            self._db_pool += (target_pool - self._db_pool) * 0.38
            self._rps += (target_rps - self._rps) * 0.35
        else:
            # Increment fault ticks and apply realistic fault physics
            for fault_key in list(self._active_faults):
                self._active_faults[fault_key] += 1
                age = self._active_faults[fault_key]

                if fault_key == "memory_leak":
                    # Silent steady memory creep + GC CPU pauses + slight latency drift
                    creep = self._rng.uniform(1.45, 2.15)
                    self._memory = self._clamp(self._memory + creep, 40.0, 98.8)
                    gc_pressure = max(0.0, (self._memory - 60.0) * 0.32)
                    self._cpu = self._clamp(self._cpu + 0.55 + gc_pressure * 0.12 + self._rng.uniform(-0.8, 1.4), 15.0, 96.0)
                    self._latency = self._clamp(self._latency + 4.5 + gc_pressure * 1.1, 35.0, 680.0)
                    if self._memory > 76.0:
                        self._error_rate = self._clamp(self._error_rate + 0.38, 0.2, 18.0)

                elif fault_key == "db_latency_spike":
                    # Rapid DB pool exhaustion & latency jump
                    pool_step = 5.5 if age <= 6 else 2.2
                    self._db_pool = self._clamp(self._db_pool + pool_step + self._rng.uniform(0.0, 1.8), 30.0, 99.0)
                    lat_step = 42.0 if age <= 6 else 18.0
                    self._latency = self._clamp(self._latency + lat_step + self._rng.uniform(-6.0, 18.0), 40.0, 920.0)
                    self._error_rate = self._clamp(self._error_rate + (0.85 if self._db_pool > 65.0 else 0.35), 0.2, 22.0)
                    self._cpu = self._clamp(self._cpu + 1.2 + self._rng.uniform(-1.0, 2.0), 20.0, 88.0)
                    self._rps = self._clamp(self._rps - 14.0, 120.0, 520.0)

                elif fault_key == "cpu_saturation":
                    cpu_step = 7.5 if age <= 5 else 2.5
                    self._cpu = self._clamp(self._cpu + cpu_step + self._rng.uniform(-1.0, 2.5), 25.0, 98.9)
                    self._latency = self._clamp(self._latency + (19.0 if self._cpu > 70.0 else 7.0), 40.0, 740.0)
                    self._error_rate = self._clamp(self._error_rate + (0.55 if self._cpu > 82.0 else 0.15), 0.2, 16.0)

                elif fault_key == "cascade_failure":
                    self._memory = self._clamp(self._memory + self._rng.uniform(1.8, 2.6), 45.0, 99.2)
                    self._db_pool = self._clamp(self._db_pool + self._rng.uniform(3.2, 5.2), 35.0, 99.2)
                    self._latency = self._clamp(self._latency + self._rng.uniform(28.0, 48.0), 50.0, 980.0)
                    self._cpu = self._clamp(self._cpu + self._rng.uniform(3.5, 6.0), 30.0, 99.0)
                    self._error_rate = self._clamp(self._error_rate + self._rng.uniform(0.8, 1.5), 0.3, 28.0)
                    self._rps = self._clamp(self._rps - 18.0, 95.0, 520.0)

        self._cpu = self._clamp(self._cpu, 4.0, 99.5)
        self._memory = self._clamp(self._memory, 18.0, 99.5)
        self._latency = self._clamp(self._latency, 18.0, 1200.0)
        self._error_rate = self._clamp(self._error_rate, 0.05, 35.0)
        self._db_pool = self._clamp(self._db_pool, 15.0, 99.5)
        self._rps = self._clamp(self._rps, 80.0, 700.0)

        db_status = self._compute_db_status(self._db_pool, self._latency)
        server_status = self._compute_server_status(
            self._cpu, self._memory, self._error_rate, self._latency
        )

        sample = {
            "tick": self._tick,
            "timestamp": ts.isoformat(),
            "cpu_percent": round(self._cpu, 2),
            "memory_percent": round(self._memory, 2),
            "network_latency_ms": round(self._latency, 2),
            "error_rate_percent": round(self._error_rate, 2),
            "db_pool_utilization_percent": round(self._db_pool, 2),
            "requests_per_sec": round(self._rps, 1),
            "db_connection_status": db_status,
            "server_status": server_status,
            "active_faults": sorted(self._active_faults.keys()),
            "nodes": self._build_node_breakdown(
                self._cpu, self._memory, self._latency, self._error_rate, db_status
            ),
            "simulated": True,
        }
        self._history.append(sample)
        return sample

    def step(self) -> dict[str, Any]:
        """Advance telemetry by one simulated tick."""
        with self._lock:
            return self._generate_sample()

    def get_latest(self, advance: bool = False) -> dict[str, Any]:
        """Return latest telemetry sample, optionally advancing one tick."""
        with self._lock:
            if advance or not self._history:
                return self._generate_sample()
            return dict(self._history[-1])

    def get_history(self, limit: int = 60) -> list[dict[str, Any]]:
        """Return recent telemetry history up to `limit` samples."""
        with self._lock:
            safe_limit = max(1, min(int(limit), self._history_limit))
            return list(self._history)[-safe_limit:]

    def get_active_faults(self) -> list[str]:
        with self._lock:
            return sorted(self._active_faults.keys())

    def toggle_fault(self, fault_type: str, enabled: bool = True) -> dict[str, Any]:
        """Enable, disable, or clear simulated fault scenarios with strict validation."""
        if not isinstance(fault_type, str) or not fault_type.strip():
            raise ValueError("fault_type must be a non-empty string.")
        normalized = fault_type.strip().lower()

        with self._lock:
            if normalized == "clear":
                self._active_faults.clear()
                sample = self._generate_sample()
                return {
                    "action": "cleared",
                    "active_faults": [],
                    "telemetry": sample,
                }

            if normalized not in SUPPORTED_FAULTS:
                valid = ", ".join(sorted(list(SUPPORTED_FAULTS.keys()) + ["clear"]))
                raise ValueError(f"Unsupported fault_type '{fault_type}'. Valid options: {valid}")

            if enabled:
                self._active_faults.setdefault(normalized, 0)
            else:
                self._active_faults.pop(normalized, None)

            sample = self._generate_sample()
            return {
                "action": "enabled" if enabled else "disabled",
                "fault_type": normalized,
                "active_faults": sorted(self._active_faults.keys()),
                "telemetry": sample,
            }

    def apply_simulated_recovery(self, strategy_id: str) -> dict[str, Any]:
        """Safely apply simulated recovery inside the digital twin (only after HITL approval)."""
        with self._lock:
            before = dict(self._history[-1])
            self._active_faults.clear()

            # Strategy-aware simulated stabilization
            if strategy_id == "graceful_pod_restart":
                self._memory = 44.0
                self._cpu = 28.5
                self._latency = 45.0
                self._error_rate = 0.25
                self._db_pool = 34.0
                self._rps = 420.0
            elif strategy_id == "horizontal_autoscale_drain":
                self._memory = 46.5
                self._cpu = 24.0
                self._latency = 39.0
                self._error_rate = 0.20
                self._db_pool = 36.0
                self._rps = 455.0
            elif strategy_id == "connection_pool_cache_reset":
                self._db_pool = 29.0
                self._latency = 38.0
                self._error_rate = 0.22
                self._cpu = 30.0
                self._memory = min(self._memory, 52.0)
                self._rps = 435.0
            else:  # circuit_breaker_throttle or fallback
                self._error_rate = 0.35
                self._latency = 48.0
                self._db_pool = 38.0
                self._cpu = 31.0
                self._memory = min(self._memory, 54.0)
                self._rps = 390.0

            after = self._generate_sample()
            return {
                "before": before,
                "after": after,
                "strategy_id": strategy_id,
                "simulated": True,
            }

    def reset_demo(self) -> dict[str, Any]:
        """Reset telemetry history back to a clean 30-point healthy baseline."""
        with self._lock:
            self._active_faults.clear()
            self._history.clear()
            self._tick = 0
            self._cpu = 28.0
            self._memory = 44.0
            self._latency = 42.0
            self._error_rate = 0.25
            self._db_pool = 32.0
            self._rps = 420.0
            self._base_time = datetime.now(timezone.utc) - timedelta(seconds=30 * 5)
            self._seed_initial_baseline(30)
            return self.get_latest(advance=False)
