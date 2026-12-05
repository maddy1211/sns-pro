"""Statistical Z-score & rolling-baseline silent anomaly detection engine."""

from __future__ import annotations

import math
from typing import Any


METRIC_SPECS = [
    {
        "field": "memory_percent",
        "code": "SILENT_MEMORY_CREEP",
        "label": "Memory Utilization",
        "unit": "%",
        "min_std": 1.2,
        "drift_slope_threshold": 0.65,
        "hard_warn": 74.0,
        "hard_crit": 88.0,
    },
    {
        "field": "network_latency_ms",
        "code": "SILENT_LATENCY_DRIFT",
        "label": "Network Latency",
        "unit": "ms",
        "min_std": 4.5,
        "drift_slope_threshold": 5.0,
        "hard_warn": 150.0,
        "hard_crit": 380.0,
    },
    {
        "field": "db_pool_utilization_percent",
        "code": "DB_POOL_EXHAUSTION",
        "label": "DB Connection Pool",
        "unit": "%",
        "min_std": 2.0,
        "drift_slope_threshold": 1.4,
        "hard_warn": 68.0,
        "hard_crit": 86.0,
    },
    {
        "field": "cpu_percent",
        "code": "CPU_CONTENTION",
        "label": "CPU Utilization",
        "unit": "%",
        "min_std": 2.2,
        "drift_slope_threshold": 1.5,
        "hard_warn": 70.0,
        "hard_crit": 88.0,
    },
    {
        "field": "error_rate_percent",
        "code": "ERROR_RATE_SURGE",
        "label": "HTTP 5xx Error Rate",
        "unit": "%",
        "min_std": 0.15,
        "drift_slope_threshold": 0.15,
        "hard_warn": 1.5,
        "hard_crit": 5.0,
    },
]


class DetectionEngine:
    """Detects silent drifts and statistical anomalies prior to hard service outages."""

    @staticmethod
    def _mean_std(values: list[float], min_std: float) -> tuple[float, float]:
        if not values:
            return 0.0, min_std
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / max(1, len(values))
        std = max(math.sqrt(variance), min_std)
        return mean, std

    @staticmethod
    def _linear_slope(values: list[float]) -> float:
        n = len(values)
        if n < 3:
            return 0.0
        x_mean = (n - 1) / 2.0
        y_mean = sum(values) / n
        num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
        den = sum((i - x_mean) ** 2 for i in range(n))
        return num / den if den > 0 else 0.0

    def analyze(self, history: list[dict[str, Any]]) -> dict[str, Any]:
        """Evaluate rolling telemetry history and surface silent & active anomalies."""
        if not history:
            raise ValueError("Telemetry history cannot be empty for anomaly detection.")

        latest = history[-1]
        # Anchor baseline to earliest healthy/reference window so gradual creep stays visible
        baseline_end = max(10, min(24, len(history) - 6)) if len(history) > 14 else len(history)
        baseline_window = history[:baseline_end]
        recent_window = history[-min(8, len(history)) :]

        anomalies: list[dict[str, Any]] = []
        metric_profiles: list[dict[str, Any]] = []
        max_z = 0.0

        for spec in METRIC_SPECS:
            field = spec["field"]
            baseline_vals = [float(item[field]) for item in baseline_window]
            recent_vals = [float(item[field]) for item in recent_window]
            actual = float(latest[field])

            mean, std = self._mean_std(baseline_vals, spec["min_std"])
            z_score = (actual - mean) / std
            slope = self._linear_slope(recent_vals)
            delta = actual - mean
            abs_z = abs(z_score)
            max_z = max(max_z, z_score)

            is_positive_drift = slope >= spec["drift_slope_threshold"] and z_score >= 1.5
            is_z_breach = z_score >= 2.2
            is_hard_breach = actual >= spec["hard_warn"]

            profile = {
                "metric": field,
                "label": spec["label"],
                "unit": spec["unit"],
                "baseline_mean": round(mean, 2),
                "baseline_std": round(std, 2),
                "actual": round(actual, 2),
                "delta": round(delta, 2),
                "z_score": round(z_score, 2),
                "slope_per_tick": round(slope, 3),
                "status": "NORMAL",
            }

            if is_z_breach or is_positive_drift or is_hard_breach:
                is_silent = actual < spec["hard_crit"] and (is_positive_drift or (2.0 <= z_score < 4.5))
                if actual >= spec["hard_crit"] or z_score >= 5.0:
                    severity = "CRITICAL"
                elif z_score >= 3.0 or actual >= spec["hard_warn"] or (is_positive_drift and z_score >= 2.0):
                    severity = "WARNING"
                else:
                    severity = "INFO"

                profile["status"] = severity
                confidence = int(min(99, max(55, 52 + abs_z * 9.5 + (8 if is_positive_drift else 0))))
                anomalies.append(
                    {
                        "anomaly_type": spec["code"],
                        "metric": field,
                        "label": spec["label"],
                        "severity": severity,
                        "silent_failure": is_silent,
                        "z_score": round(z_score, 2),
                        "baseline_mean": round(mean, 2),
                        "actual_value": round(actual, 2),
                        "delta": round(delta, 2),
                        "slope_per_tick": round(slope, 3),
                        "unit": spec["unit"],
                        "confidence": confidence,
                        "detected_at": latest["timestamp"],
                        "summary": (
                            f"{spec['label']} drifted to {round(actual, 2)}{spec['unit']} "
                            f"(baseline {round(mean, 2)}{spec['unit']}, Z={round(z_score, 2)}, "
                            f"slope={round(slope, 2)}{spec['unit']}/tick)."
                        ),
                    }
                )

            metric_profiles.append(profile)

        anomalies.sort(key=lambda a: (a["severity"] != "CRITICAL", -abs(a["z_score"])))
        silent_detected = any(a["silent_failure"] for a in anomalies)
        anomaly_score = int(
            min(
                100,
                max(
                    0,
                    max_z * 14.0 + len(anomalies) * 9.0 + (12.0 if silent_detected else 0.0),
                ),
            )
        )

        # Build baseline vs actual drift series for visualization (last 30 points)
        drift_slice = history[-min(30, len(history)) :]
        mem_base = next(p["baseline_mean"] for p in metric_profiles if p["metric"] == "memory_percent")
        lat_base = next(p["baseline_mean"] for p in metric_profiles if p["metric"] == "network_latency_ms")
        drift_series = [
            {
                "tick": item["tick"],
                "timestamp": item["timestamp"],
                "memory_actual": item["memory_percent"],
                "memory_baseline": mem_base,
                "latency_actual": item["network_latency_ms"],
                "latency_baseline": lat_base,
            }
            for item in drift_slice
        ]

        return {
            "tick": latest["tick"],
            "timestamp": latest["timestamp"],
            "anomaly_score": anomaly_score,
            "anomaly_count": len(anomalies),
            "silent_failure_detected": silent_detected,
            "anomalies": anomalies,
            "metric_profiles": metric_profiles,
            "drift_series": drift_series,
            "simulated": True,
        }
