"""Tests for AI detection, Treatment Planner, Disease Risk, Crop Advisor, Knowledge Assistant, and i18n."""

from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

from PIL import Image

from app.i18n import load_locale, translate
from app.models.agriculture import DiseaseAnalysis, TreatmentPlan
from app.models.system import Notification
from app.services.copilot import answer_knowledge_question
from app.services.crop_advisor import recommend_crops
from app.services.disease_ai import run_plant_disease_inference
from app.services.risk_engine import assess_disease_risk
from app.services.treatment_kb import lookup_disease_guidance
from tests.conftest import create_user, login_as


def _make_test_image_bytes(color=(40, 140, 60), size=(256, 256)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="JPEG")
    return buf.getvalue()


def test_i18n_key_parity_across_en_hi_gu():
    def flatten_keys(d, prefix=""):
        keys = set()
        for k, v in d.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                keys.update(flatten_keys(v, full))
            else:
                keys.add(full)
        return keys

    en_keys = flatten_keys(load_locale("en"))
    hi_keys = flatten_keys(load_locale("hi"))
    gu_keys = flatten_keys(load_locale("gu"))

    assert en_keys == hi_keys
    assert en_keys == gu_keys
    assert translate("app.name", lang="gu") == "AgriTech"


def test_disease_upload_rejects_corrupt_and_unsupported_files(app, client):
    with app.app_context():
        create_user("farmer", "farmer_ai@test.com")
    login_as(client, "farmer_ai@test.com", "TestPass@123")

    assert client.post(
        "/farmer/disease-detect",
        data={"plant_image": (io.BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    ).status_code == 400

    assert client.post(
        "/farmer/disease-detect",
        data={"plant_image": (io.BytesIO(b"not-a-real-jpeg"), "leaf.jpg")},
        content_type="multipart/form-data",
    ).status_code == 400


def test_disease_yolo_inference_planner_and_uncertain_path(app, client):
    with app.app_context():
        farmer = create_user("farmer", "farmer_real_ai@test.com")
        farmer_id = farmer.id
    login_as(client, "farmer_real_ai@test.com", "TestPass@123")

    img_bytes = _make_test_image_bytes()

    # Without model configured -> clean 503 warning rather than fake prediction
    unconfigured = client.post(
        "/farmer/disease-detect",
        data={"plant_image": (io.BytesIO(img_bytes), "leaf.jpg")},
        content_type="multipart/form-data",
    )
    assert unconfigured.status_code == 503

    # Mock confident YOLO11m classification output -> identified + Recovery Planner (#8)
    mock_probs_ok = MagicMock()
    mock_probs_ok.top5 = [0, 1]
    mock_probs_ok.top5conf.tolist.return_value = [0.91, 0.06]
    mock_res_ok = MagicMock()
    mock_res_ok.probs = mock_probs_ok
    mock_res_ok.names = {0: "tomato_early_blight", 1: "wheat_rust"}
    mock_model_ok = MagicMock()
    mock_model_ok.predict.return_value = [mock_res_ok]

    with patch("app.services.disease_ai.get_yolo_model", return_value=(mock_model_ok, {})):
        resp = client.post(
            "/farmer/disease-detect",
            data={"plant_image": (io.BytesIO(img_bytes), "leaf.jpg")},
            content_type="multipart/form-data",
        )
        assert resp.status_code == 200
        assert b"Tomato" in resp.data

    analysis = DiseaseAnalysis.query.filter_by(user_id=farmer_id).first()
    assert analysis is not None

    plan_resp = client.post(f"/farmer/treatment-planner/create/{analysis.id}", follow_redirects=True)
    assert plan_resp.status_code == 200
    plan = TreatmentPlan.query.filter_by(user_id=farmer_id).first()
    assert plan is not None
    assert client.post(f"/farmer/treatment-planner/{plan.id}/step/0", follow_redirects=True).status_code == 200

    # Mock low-confidence YOLO output -> uncertain routing
    mock_probs_low = MagicMock()
    mock_probs_low.top5 = [0, 1]
    mock_probs_low.top5conf.tolist.return_value = [0.22, 0.19]
    mock_res_low = MagicMock()
    mock_res_low.probs = mock_probs_low
    mock_res_low.names = {0: "tomato_early_blight", 1: "wheat_rust"}
    mock_model_low = MagicMock()
    mock_model_low.predict.return_value = [mock_res_low]

    with patch("app.services.disease_ai.get_yolo_model", return_value=(mock_model_low, {})):
        out = run_plant_disease_inference(
            raw_bytes=img_bytes,
            model_path="fake_model.pt",
            confidence_threshold=0.55,
            uncertain_threshold=0.35,
            demo_mode=False,
        )
        assert out["ok"] is True
        assert out["status"] == "uncertain"


def test_risk_engine_crop_advisor_and_knowledge_assistant(app):
    with app.app_context():
        farmer = create_user("farmer", "risk_farmer@test.com")
        gu_guide = lookup_disease_guidance("tomato_early_blight", "gu")
        assert gu_guide is not None
        assert "ICAR" in gu_guide["source_reference"]

        weather = {"available": True, "temperature_c": 27.0, "humidity_pct": 85, "precip_probability": 70, "wind_kmh": 10.0, "provider": "Test"}
        with app.test_request_context():
            risk = assess_disease_risk(farmer, weather, [], [], lang="en", dispatch_notifications=True)
        assert risk["level"] in ("moderate", "high")
        assert Notification.query.filter_by(user_id=farmer.id, category="weather_alert").count() >= 1

        qa = answer_knowledge_question("how to collect soil sample", lang="hi")
        assert qa["mode"] == "curated_kb"
        assert len(qa["matches"]) >= 1

    advice = recommend_crops(
        {"season": "rabi", "soil_type": "alluvial", "water_availability": "moderate", "ph": 7.0},
        {"soil_and_npk": "simulated"},
        lang="hi",
    )
    assert len(advice["suggestions"]) >= 1
    assert any("Simulated" in lim for lim in advice["limitations"])


def test_remote_huggingface_yolo_inference(app):
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(34, 139, 34)).save(buf, format="JPEG")
    img_bytes = buf.getvalue()

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"predicted_class": "Tomato___Early_blight", "confidence": 0.912}

    with patch("requests.post", return_value=mock_resp) as post_mock:
        out = run_plant_disease_inference(
            raw_bytes=img_bytes,
            model_path="",
            remote_url="https://example-user-agritech.hf.space",
            remote_token="secret-tok",
            confidence_threshold=0.55,
            uncertain_threshold=0.35,
        )
    assert out["ok"] is True
    assert out["inference_mode"] == "yolo_remote"
    assert out["status"] == "identified"
    assert out["predicted_class"] == "tomato_early_blight"
    assert out["confidence"] == 0.912
    assert post_mock.call_args.args[0] == "https://example-user-agritech.hf.space/predict"
    assert post_mock.call_args.kwargs["headers"]["X-API-Token"] == "secret-tok"

    # Gradio 5 Space SSE format with percentage confidence (0..100)
    gradio_call_resp = MagicMock()
    gradio_call_resp.status_code = 200
    gradio_call_resp.json.return_value = {"event_id": "evt123"}
    gradio_sse_resp = MagicMock()
    gradio_sse_resp.raise_for_status.return_value = None
    gradio_sse_resp.text = (
        'event: complete\n'
        'data: [{"predicted_class": "tomato_early_blight", "confidence": 88.5, '
        '"top_5_predictions": [{"disease": "tomato_early_blight", "confidence": 88.5}, {"disease": "wheat_rust", "confidence": 6.2}]}]\n'
    )
    with patch("requests.post", return_value=gradio_call_resp), patch("requests.get", return_value=gradio_sse_resp):
        g_out = run_plant_disease_inference(
            raw_bytes=img_bytes,
            model_path="",
            remote_url="https://example-user-agritech.hf.space",
        )
    assert g_out["ok"] is True
    assert g_out["status"] == "identified"
    assert g_out["predicted_class"] == "tomato_early_blight"
    assert g_out["confidence"] == 0.885

