"""Time-series trend, linear regression, & EWMA failure risk predictor."""

from __future__ import annotations

from typing import Any


CRITICAL_THRESHOLDS = {
    "memory_percent": {"limit": 95.0, "min_slope": 0.35, "vector": "memory_exhaustion", "label": "Memory OOM Threshold (95%)"},
    "cpu_percent": {"limit": 95.0, "min_slope": 0.45, "vector": "cpu_saturation", "label": "CPU Saturation (95%)"},
    "network_latency_ms": {"limit": 850.0, "min_slope": 4.0, "vector": "latency_sla_breach", "label": "Latency Timeout Ceiling (850ms)"},
    "db_pool_utilization_percent": {"limit": 96.0, "min_slope": 0.6, "vector": "db_pool_collapse", "label": "DB Pool Exhaustion (96%)"},
    "error_rate_percent": {"limit": 15.0, "min_slope": 0.12, "vector": "service_error_storm", "label": "Error Storm Threshold (15%)"},
}


class PredictionEngine:
    """Forecasts failure probability, risk tier, and Time-to-Failure via OLS + EWMA."""

    def __init__(self, alpha: float = 0.35, minutes_per_tick: float = 0.5) -> None:
        self._alpha = alpha
        self._minutes_per_tick = minutes_per_tick

    def _ewma(self, values: list[float]) -> float:
        if not values:
            return 0.0
        ewma = values[0]
        for v in values[1:]:
            ewma = self._alpha * v + (1.0 - self._alpha) * ewma
        return ewma

    @staticmethod
    def _ols_regression(values: list[float]) -> tuple[float, float]:
        n = len(values)
        if n < 2:
            return (0.0, values[-1] if values else 0.0)
        x_mean = (n - 1) / 2.0
        y_mean = sum(values) / n
        num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
        den = sum((i - x_mean) ** 2 for i in range(n))
        slope = num / den if den > 0 else 0.0
        intercept = y_mean - slope * x_mean
        return slope, intercept

    def predict(
        self,
        history: list[dict[str, Any]],
        detection_result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compute risk level, time-to-failure estimate, EWMA metrics, and trajectory."""
        if not history:
            raise ValueError("Telemetry history cannot be empty for failure prediction.")

        window = history[-min(12, len(history)) :]
        latest = window[-1]

        metric_forecasts: dict[str, dict[str, Any]] = {}
        ttf_candidates: list[tuple[float, str, str]] = []
        proximity_scores: list[float] = []

        for field, cfg in CRITICAL_THRESHOLDS.items():
            series = [float(item[field]) for item in window]
            current = series[-1]
            ewma_val = self._ewma(series)
            slope, _ = self._ols_regression(series)

            limit = cfg["limit"]
            proximity = min(1.0, max(0.0, current / limit))
            # Amplify proximity once metric passes 55% of threshold
            weighted_prox = max(0.0, (proximity - 0.35) / 0.65) * 85.0
            trend_bonus = min(30.0, max(0.0, slope / cfg["min_slope"]) * 8.5) if slope > 0 else 0.0
            proximity_scores.append(min(100.0, weighted_prox + trend_bonus))

            ttf_minutes: float | None = None
            if current >= limit:
                ttf_minutes = 0.0
            elif slope >= cfg["min_slope"]:
                ticks_left = (limit - current) / slope
                ttf_minutes = round(max(0.5, ticks_left * self._minutes_per_tick), 1)

            if ttf_minutes is not None:
                ttf_candidates.append((ttf_minutes, cfg["vector"], cfg["label"]))

            metric_forecasts[field] = {
                "current": round(current, 2),
                "ewma": round(ewma_val, 2),
                "slope_per_tick": round(slope, 3),
                "threshold": limit,
                "projected_5m": round(min(limit * 1.15, max(0.0, current + slope * (5.0 / self._minutes_per_tick))), 2),
                "projected_15m": round(min(limit * 1.25, max(0.0, current + slope * (15.0 / self._minutes_per_tick))), 2),
                "ttf_minutes": ttf_minutes,
            }

        anomaly_boost = 0.0
        if detection_result:
            anomaly_boost = detection_result.get("anomaly_score", 0) * 0.28

        peak_metric_risk = max(proximity_scores) if proximity_scores else 0.0
        avg_top2 = (
            sum(sorted(proximity_scores, reverse=True)[:2]) / min(2, len(proximity_scores))
            if proximity_scores
            else 0.0
        )
        raw_risk = 0.60 * peak_metric_risk + 0.22 * avg_top2 + anomaly_boost
        risk_score = int(min(99, max(4, round(raw_risk))))

        if risk_score >= 80:
            risk_level = "CRITICAL"
        elif risk_score >= 55:
            risk_level = "HIGH"
        elif risk_score >= 30:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        if ttf_candidates:
            ttf_candidates.sort(key=lambda item: item[0])
            min_ttf, primary_vector, target_label = ttf_candidates[0]
            ttf_label = "IMMEDIATE (< 1 min)" if min_ttf <= 0.5 else f"~{min_ttf:.1f} min"
        else:
            min_ttf = None
            primary_vector = "nominal"
            target_label = "No threshold breach projected"
            ttf_label = "Stable (> 120 min)"

        # Build 6-step forward trajectory (+2m .. +12m)
        projected_trajectory = []
        for step_min in (2, 4, 6, 8, 10, 12):
            ticks_ahead = step_min / self._minutes_per_tick
            mem_f = metric_forecasts["memory_percent"]
            cpu_f = metric_forecasts["cpu_percent"]
            lat_f = metric_forecasts["network_latency_ms"]
            err_f = metric_forecasts["error_rate_percent"]
            projected_trajectory.append(
                {
                    "horizon": f"+{step_min}m",
                    "memory_percent": round(min(100.0, max(10.0, mem_f["current"] + mem_f["slope_per_tick"] * ticks_ahead)), 2),
                    "cpu_percent": round(min(100.0, max(5.0, cpu_f["current"] + cpu_f["slope_per_tick"] * ticks_ahead)), 2),
                    "network_latency_ms": round(min(1500.0, max(15.0, lat_f["current"] + lat_f["slope_per_tick"] * ticks_ahead)), 2),
                    "error_rate_percent": round(min(40.0, max(0.05, err_f["current"] + err_f["slope_per_tick"] * ticks_ahead)), 2),
                }
            )

        explanation = self._build_explanation(
            risk_level=risk_level,
            risk_score=risk_score,
            ttf_label=ttf_label,
            primary_vector=primary_vector,
            target_label=target_label,
            forecasts=metric_forecasts,
            active_faults=latest.get("active_faults", []),
        )

        return {
            "tick": latest["tick"],
            "timestamp": latest["timestamp"],
            "risk_score": risk_score,
            "risk_level": risk_level,
            "time_to_failure_minutes": min_ttf,
            "time_to_failure_label": ttf_label,
            "primary_risk_vector": primary_vector,
            "target_threshold_label": target_label,
            "metric_forecasts": metric_forecasts,
            "projected_trajectory": projected_trajectory,
            "explanation": explanation,
            "simulated": True,
        }

    @staticmethod
    def _build_explanation(
        risk_level: str,
        risk_score: int,
        ttf_label: str,
        primary_vector: str,
        target_label: str,
        forecasts: dict[str, dict[str, Any]],
        active_faults: list[str],
    ) -> str:
        if risk_level == "LOW" and primary_vector == "nominal":
            return (
                f"Cluster telemetry is operating within steady EWMA envelopes (Risk Score {risk_score}/100). "
                "No runaway regression slopes detected across CPU, memory, latency, or DB pool metrics."
            )

        mem = forecasts["memory_percent"]
        lat = forecasts["network_latency_ms"]
        pool = forecasts["db_pool_utilization_percent"]
        fault_str = f" Active simulated triggers: {', '.join(active_faults)}." if active_faults else ""

        return (
            f"{risk_level} failure risk ({risk_score}/100) driven by {primary_vector.replace('_', ' ')} "
            f"heading toward {target_label} in {ttf_label}. "
            f"Memory EWMA is {mem['ewma']}% (slope {mem['slope_per_tick']:+.2f}%/tick), "
            f"Latency EWMA is {lat['ewma']}ms (slope {lat['slope_per_tick']:+.1f}ms/tick), "
            f"and DB Pool EWMA is {pool['ewma']}%.{fault_str}"
        )
