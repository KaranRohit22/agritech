"""End-to-end QA tests for AI Detection -> Treatment Planner -> Disease Risk -> Notifications workflow."""

import io
import json
from unittest.mock import patch

from PIL import Image

from app.extensions import db
from app.models import DiseaseAnalysis, DiseaseRiskAlert, FarmCrop, Notification, TreatmentPlan
from tests.conftest import create_user, login_as


def _make_leaf_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (256, 256), color=(45, 130, 55)).save(buf, format="JPEG")
    return buf.getvalue()


def test_high_confidence_detection_triggers_auto_plan_risk_alert_and_notifications(client, app):
    with app.app_context():
        farmer = create_user("farmer", "workflow_hi@test.in", district="Anand")
        crop = FarmCrop(farmer_id=farmer.id, crop_name="Tomato", season="kharif", status="active")
        db.session.add(crop)
        db.session.commit()
        farmer_id = farmer.id
        crop_id = crop.id

    login_as(client, "workflow_hi@test.in", "TestPass@123")

    high_inf = {
        "ok": True,
        "inference_mode": "yolo_remote",
        "is_demo": False,
        "status": "identified",
        "predicted_class": "tomato_late_blight",
        "display_label": "Tomato — Late Blight",
        "confidence": 0.91,
        "top_predictions": [{"class_key": "tomato_late_blight", "label": "Tomato — Late Blight", "confidence": 0.91}],
        "uncertain_reason": None,
    }
    humid_weather = {
        "available": True,
        "temperature_c": 24.0,
        "humidity_pct": 88,
        "precip_probability": 75,
        "wind_kmh": 12.0,
        "provider": "Open-Meteo",
    }

    with patch("app.routes.farmer.run_plant_disease_inference", return_value=high_inf), patch(
        "app.routes.farmer.get_weather_for_district", return_value=humid_weather
    ):
        resp = client.post(
            "/farmer/disease-detect",
            data={"plant_image": (io.BytesIO(_make_leaf_bytes()), "leaf.jpg"), "farm_crop_id": str(crop_id)},
            content_type="multipart/form-data",
        )
    assert resp.status_code == 200

    with app.app_context():
        analysis = DiseaseAnalysis.query.filter_by(user_id=farmer_id).first()
        assert analysis is not None
        assert analysis.predicted_class == "tomato_late_blight"

        plan = TreatmentPlan.query.filter_by(user_id=farmer_id, analysis_id=analysis.id).first()
        assert plan is not None
        assert "Tomato" in plan.title
        steps = json.loads(plan.steps_json)
        assert any(s.get("kind") == "weather_adjusted" and "rain" in s["task"].lower() for s in steps)

        alert = DiseaseRiskAlert.query.filter_by(user_id=farmer_id, disease_key="tomato_late_blight").first()
        assert alert is not None
        assert alert.risk_level == "critical"
        assert alert.risk_score >= 80
        assert alert.crop_name == "Tomato"

        assert Notification.query.filter_by(user_id=farmer_id, category="farming_recommendation").count() == 1
        assert Notification.query.filter_by(user_id=farmer_id, category="disease_risk").count() == 1


def test_low_confidence_uncertain_blocks_treatment_and_disease_alerts(client, app):
    with app.app_context():
        farmer = create_user("farmer", "workflow_unc@test.in", district="Surat")
        farmer_id = farmer.id

    login_as(client, "workflow_unc@test.in", "TestPass@123")

    uncertain_inf = {
        "ok": True,
        "inference_mode": "yolo_remote",
        "is_demo": False,
        "status": "uncertain",
        "predicted_class": "tomato_early_blight",
        "display_label": "Uncertain / Low-Confidence Screening",
        "confidence": 0.24,
        "top_predictions": [{"class_key": "tomato_early_blight", "label": "Tomato — Early Blight", "confidence": 0.24}],
        "uncertain_reason": "Prediction confidence is too low.",
    }
    dry_weather = {"available": False, "provider": "Unavailable"}

    with patch("app.routes.farmer.run_plant_disease_inference", return_value=uncertain_inf), patch(
        "app.routes.farmer.get_weather_for_district", return_value=dry_weather
    ):
        resp = client.post(
            "/farmer/disease-detect",
            data={"plant_image": (io.BytesIO(_make_leaf_bytes()), "blur.jpg")},
            content_type="multipart/form-data",
        )
    assert resp.status_code == 200

    with app.app_context():
        assert TreatmentPlan.query.filter_by(user_id=farmer_id).count() == 0
        assert DiseaseRiskAlert.query.filter_by(user_id=farmer_id).count() == 0
        assert Notification.query.filter_by(user_id=farmer_id, category="disease_risk").count() == 0


def test_high_ai_confidence_with_unfavorable_weather_does_not_force_high_risk_and_deduplicates(client, app):
    with app.app_context():
        farmer = create_user("farmer", "workflow_dedup@test.in", district="Rajkot")
        farmer_id = farmer.id

    login_as(client, "workflow_dedup@test.in", "TestPass@123")

    # 96% confidence fungal blight, but hot & bone-dry weather (humidity 22%, temp 39C, rain 0%)
    inf = {
        "ok": True,
        "inference_mode": "yolo_remote",
        "is_demo": False,
        "status": "identified",
        "predicted_class": "rice_leaf_blast",
        "display_label": "Rice — Leaf Blast",
        "confidence": 0.96,
        "top_predictions": [{"class_key": "rice_leaf_blast", "label": "Rice — Leaf Blast", "confidence": 0.96}],
        "uncertain_reason": None,
    }
    dry_hot_weather = {
        "available": True,
        "temperature_c": 39.0,
        "humidity_pct": 22,
        "precip_probability": 0,
        "wind_kmh": 8.0,
        "provider": "Open-Meteo",
    }

    with patch("app.routes.farmer.run_plant_disease_inference", return_value=inf), patch(
        "app.routes.farmer.get_weather_for_district", return_value=dry_hot_weather
    ):
        client.post(
            "/farmer/disease-detect",
            data={"plant_image": (io.BytesIO(_make_leaf_bytes()), "rice1.jpg")},
            content_type="multipart/form-data",
        )
        # Repeat same detection -> should update existing plan/alert, not duplicate!
        client.post(
            "/farmer/disease-detect",
            data={"plant_image": (io.BytesIO(_make_leaf_bytes()), "rice2.jpg")},
            content_type="multipart/form-data",
        )

    with app.app_context():
        alerts = DiseaseRiskAlert.query.filter_by(user_id=farmer_id, disease_key="rice_leaf_blast").all()
        assert len(alerts) == 1
        assert alerts[0].risk_level == "low"
        assert TreatmentPlan.query.filter_by(user_id=farmer_id, disease_key="rice_leaf_blast").count() == 1
        assert Notification.query.filter_by(user_id=farmer_id, category="farming_recommendation").count() == 1
