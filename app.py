"""SENTINEL X — Single-port Flask REST API & Static SPA Server."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from backend.config import Settings, load_settings
from backend.engines.detection_engine import DetectionEngine
from backend.engines.monitoring_engine import SUPPORTED_FAULTS, MonitoringEngine
from backend.engines.prediction_engine import PredictionEngine
from backend.engines.simulation_engine import SimulationEngine
from backend.services.firestore_service import FirestoreService
from backend.services.gemini_service import GeminiService

ROOT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT_DIR / "frontend"


def create_app(custom_settings: Settings | None = None) -> Flask:
    """Application factory creating configured Flask instance and engines."""
    settings = custom_settings or load_settings()

    app = Flask(
        __name__,
        static_folder=str(FRONTEND_DIR),
        static_url_path="",
    )
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    monitoring = MonitoringEngine(history_limit=settings.history_limit)
    detector = DetectionEngine()
    predictor = PredictionEngine()
    simulator = SimulationEngine()
    storage = FirestoreService(
        data_dir=settings.data_dir,
        credentials_path=settings.firebase_credentials_path,
    )
    gemini = GeminiService(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
    )

    state_lock = threading.RLock()
    latest_rca_holder: dict[str, Any] = {"report": None, "matched_ids": []}

    # Expose services on app.config for testing/inspection
    app.config["SENTINEL_SERVICES"] = {
        "settings": settings,
        "monitoring": monitoring,
        "detector": detector,
        "predictor": predictor,
        "simulator": simulator,
        "storage": storage,
        "gemini": gemini,
    }

    @app.get("/")
    def serve_index():
        return send_from_directory(str(FRONTEND_DIR), "index.html")

    @app.get("/api/health")
    def api_health():
        latest = monitoring.get_latest(advance=False)
        return jsonify(
            {
                "status": "ok",
                "service": "SENTINEL X",
                "simulated_telemetry": True,
                "storage": storage.get_backend_status(),
                "gemini": gemini.get_status(),
                "active_faults": latest.get("active_faults", []),
                "supported_faults": SUPPORTED_FAULTS,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    @app.get("/api/telemetry")
    def api_telemetry():
        tick_param = request.args.get("tick", "true").strip().lower()
        advance = tick_param not in {"false", "0", "no"}
        try:
            limit = int(request.args.get("limit", "45"))
        except ValueError:
            return jsonify({"error": "Invalid 'limit' query parameter; must be an integer."}), 400

        latest = monitoring.get_latest(advance=advance)
        history = monitoring.get_history(limit=limit)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)

        return jsonify(
            {
                "telemetry": latest,
                "history": history,
                "detection": detection,
                "prediction": prediction,
                "supported_faults": SUPPORTED_FAULTS,
                "simulated": True,
            }
        )

    @app.post("/api/inject-fault")
    def api_inject_fault():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Request body must be valid JSON."}), 400

        fault_type = payload.get("fault_type")
        enabled = payload.get("enabled", True)
        if not isinstance(enabled, bool):
            return jsonify({"error": "'enabled' must be a boolean."}), 400

        try:
            result = monitoring.toggle_fault(fault_type=fault_type, enabled=enabled)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        history = monitoring.get_history(limit=45)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)

        return jsonify(
            {
                **result,
                "history": history,
                "detection": detection,
                "prediction": prediction,
                "simulated": True,
            }
        )

    @app.post("/api/reset-demo")
    def api_reset_demo():
        latest = monitoring.reset_demo()
        history = monitoring.get_history(limit=45)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)
        with state_lock:
            latest_rca_holder["report"] = None
            latest_rca_holder["matched_ids"] = []
        return jsonify(
            {
                "status": "reset",
                "telemetry": latest,
                "history": history,
                "detection": detection,
                "prediction": prediction,
            }
        )

    @app.get("/api/predict")
    def api_predict():
        latest = monitoring.get_latest(advance=False)
        history = monitoring.get_history(limit=60)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)
        return jsonify(
            {
                "telemetry": latest,
                "detection": detection,
                "prediction": prediction,
                "simulated": True,
            }
        )

    @app.post("/api/analyze-rca")
    def api_analyze_rca():
        latest = monitoring.get_latest(advance=False)
        history = monitoring.get_history(limit=60)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)
        memory_matches = storage.find_matching_memories(
            anomalies=detection.get("anomalies", []),
            active_faults=latest.get("active_faults", []),
        )

        rca_report = gemini.analyze_rca(
            telemetry=latest,
            detection=detection,
            prediction=prediction,
            memory_matches=memory_matches,
        )
        storage.save_rca_report(rca_report)

        with state_lock:
            latest_rca_holder["report"] = rca_report
            latest_rca_holder["matched_ids"] = [m["incident_id"] for m in memory_matches[:3]]

        return jsonify(
            {
                "rca": rca_report,
                "memory_matches": memory_matches,
                "detection": detection,
                "prediction": prediction,
                "telemetry": latest,
                "simulated": True,
            }
        )

    @app.post("/api/simulate-recovery")
    def api_simulate_recovery():
        latest = monitoring.get_latest(advance=False)
        history = monitoring.get_history(limit=60)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)

        with state_lock:
            cached_rca = latest_rca_holder.get("report")

        sim_result = simulator.run_simulation(
            telemetry=latest,
            detection=detection,
            prediction=prediction,
            rca_report=cached_rca,
        )
        storage.save_simulation_record(sim_result)

        return jsonify(sim_result)

    @app.post("/api/approve-recovery")
    def api_approve_recovery():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Request body must be valid JSON."}), 400

        simulation_id = payload.get("simulation_id", "")
        strategy_id = payload.get("strategy_id", "")
        operator_confirmed = payload.get("operator_confirmed", False)
        operator_name = payload.get("operator_name", "")
        notes = str(payload.get("notes", "")).strip()

        try:
            sim_record, chosen_strategy = simulator.validate_approval(
                simulation_id=simulation_id,
                strategy_id=strategy_id,
                operator_confirmed=operator_confirmed,
                operator_name=operator_name,
            )
        except PermissionError as exc:
            return jsonify({"error": str(exc), "gate_blocked": True}), 403
        except KeyError as exc:
            return jsonify({"error": str(exc)}), 404
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        recovery_delta = monitoring.apply_simulated_recovery(strategy_id)
        before = recovery_delta["before"]
        after = recovery_delta["after"]

        with state_lock:
            cached_rca = latest_rca_holder.get("report")
            matched_ids = list(latest_rca_holder.get("matched_ids", []))
            latest_rca_holder["report"] = None
            latest_rca_holder["matched_ids"] = []

        anomaly_tags = list({a["anomaly_type"] for a in detector.analyze(monitoring.get_history(45)).get("anomalies", [])})
        pattern_tags = sorted(set(sim_record.get("active_faults", [])) | set(anomaly_tags))
        if not pattern_tags:
            pattern_tags = [strategy_id]

        ttf_est = 35
        if sim_record.get("risk_level") == "CRITICAL":
            ttf_est = 60
        elif sim_record.get("risk_level") == "HIGH":
            ttf_est = 45

        incident_id = f"INC-{datetime.now(timezone.utc).strftime('%Y')}-{uuid.uuid4().hex[:4].upper()}"
        incident_record = {
            "incident_id": incident_id,
            "title": (cached_rca or {}).get("incident_title")
            or f"Simulated Incident Mitigated via {chosen_strategy['name']}",
            "pattern_tags": pattern_tags,
            "root_cause": (cached_rca or {}).get("root_cause_summary")
            or f"Resolved telemetry degradation ({', '.join(pattern_tags)}) inside digital-twin recovery workflow.",
            "strategy_id": strategy_id,
            "strategy_name": chosen_strategy["name"],
            "severity": (cached_rca or {}).get("severity") or sim_record.get("risk_level", "MEDIUM"),
            "approved_by": operator_name.strip(),
            "approval_notes": notes or "Operator verified simulation benchmarks and approved safe execution.",
            "simulation_id": simulation_id,
            "mttr_seconds": chosen_strategy["simulated_recovery_time_sec"],
            "downtime_prevented_min": ttf_est,
            "before_metrics": {
                "cpu_percent": before["cpu_percent"],
                "memory_percent": before["memory_percent"],
                "network_latency_ms": before["network_latency_ms"],
                "error_rate_percent": before["error_rate_percent"],
            },
            "after_metrics": {
                "cpu_percent": after["cpu_percent"],
                "memory_percent": after["memory_percent"],
                "network_latency_ms": after["network_latency_ms"],
                "error_rate_percent": after["error_rate_percent"],
            },
            "reuse_count": 0,
            "created_at": sim_record["created_at"],
            "resolved_at": datetime.now(timezone.utc).isoformat(),
            "seeded": False,
            "simulated": True,
        }

        storage.save_incident(incident_record)
        storage.save_simulation_record(sim_record)
        if matched_ids:
            storage.increment_reuse_count(matched_ids)

        history = monitoring.get_history(limit=45)
        detection = detector.analyze(history)
        prediction = predictor.predict(history, detection_result=detection)

        return jsonify(
            {
                "status": "APPROVED_AND_RECOVERED",
                "incident": incident_record,
                "simulation": sim_record,
                "chosen_strategy": chosen_strategy,
                "telemetry": after,
                "history": history,
                "detection": detection,
                "prediction": prediction,
                "analytics": storage.get_analytics_summary(),
                "simulated": True,
            }
        )

    @app.get("/api/memory")
    def api_memory():
        latest = monitoring.get_latest(advance=False)
        history = monitoring.get_history(limit=45)
        detection = detector.analyze(history)
        incidents = storage.get_incidents(limit=50)
        matches = storage.find_matching_memories(
            anomalies=detection.get("anomalies", []),
            active_faults=latest.get("active_faults", []),
        )
        matched_ids = {m["incident_id"] for m in matches}

        return jsonify(
            {
                "incidents": incidents,
                "active_matches": matches,
                "matched_incident_ids": sorted(matched_ids),
                "total_entries": len(incidents),
                "total_reuses": sum(int(i.get("reuse_count", 0)) for i in incidents),
                "storage": storage.get_backend_status(),
                "simulated": True,
            }
        )

    @app.get("/api/analytics")
    def api_analytics():
        summary = storage.get_analytics_summary()
        summary["storage"] = storage.get_backend_status()
        return jsonify(summary)

    @app.errorhandler(404)
    def handle_404(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": f"Endpoint not found: {request.path}"}), 404
        return send_from_directory(str(FRONTEND_DIR), "index.html")

    @app.errorhandler(500)
    def handle_500(err):
        return jsonify({"error": "Internal server error", "detail": str(err)}), 500

    return app


app = create_app()

if __name__ == "__main__":
    cfg = load_settings()
    app.run(host=cfg.host, port=cfg.port, debug=cfg.debug, threaded=True)
