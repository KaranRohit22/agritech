"""Farmer routes covering all Farmer, AI, Weather, Risk, Assistant, and History/Report features."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from app.adapters.mandi_adapter import get_mandi_prices, get_nearby_mandis
from app.adapters.weather_adapter import DISTRICT_COORDS, get_weather_for_district, resolve_district_coords
from app.auth.decorators import role_required
from app.extensions import db, limiter
from app.i18n import get_current_language, localized_field, translate
from app.models.agriculture import CropRecommendation, DiseaseAnalysis, KnowledgeArticle, TreatmentPlan
from app.models.marketplace import BuyerOffer, Enquiry, EnquiryMessage
from app.models.system import FarmingActivity, Notification
from app.models.user import Farm, FarmCrop
from app.services.copilot import answer_knowledge_question, build_daily_copilot_plan, ensure_starter_knowledge_articles
from app.services.crop_advisor import recommend_crops
from app.services.disease_ai import (
    run_plant_disease_inference,
    save_uploaded_image,
    validate_and_assess_image,
)
from app.services.notifications import create_notification, log_farming_activity
from app.services.risk_engine import assess_disease_risk, evaluate_weather_alerts
from app.services.treatment_kb import (
    create_treatment_plan_from_analysis,
    ensure_starter_disease_kb,
    lookup_disease_guidance,
)

farmer_bp = Blueprint("farmer", __name__, url_prefix="/farmer")


def _validate_owned_farm_id(user_id: int, farm_id: int | None) -> tuple[int | None, bool]:
    """Ensure optional farm_id references an existing Farm owned by user_id."""
    if farm_id is None:
        return None, True
    farm = Farm.query.filter_by(id=farm_id, farmer_id=user_id).first()
    return (farm.id, True) if farm else (None, False)


def _csv_safe(value: object) -> object:
    """Prevent spreadsheet formula injection in exported CSV text cells."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


@farmer_bp.route("")
@farmer_bp.route("/")
def index():
    return redirect(url_for("farmer.dashboard"))


@farmer_bp.route("/dashboard")
@role_required("farmer")
def dashboard():
    user = g.current_user
    lang = get_current_language()

    weather = get_weather_for_district(
        district=user.district,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
        lat=user.latitude,
        lon=user.longitude,
        lang=lang,
    )
    active_crops = FarmCrop.query.filter_by(farmer_id=user.id, status="active").order_by(FarmCrop.updated_at.desc()).all()
    recent_scans = DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).limit(5).all()
    risk = assess_disease_risk(user, weather, active_crops, recent_scans, lang=lang, dispatch_notifications=True)
    db.session.commit()

    mandi_highlights = get_mandi_prices(district=user.district, include_demo=False)[:4]
    if not mandi_highlights:
        mandi_highlights = get_mandi_prices(include_demo=False)[:4]

    farmer_lat, farmer_lon = (user.latitude, user.longitude) if (user.latitude is not None and user.longitude is not None) else (None, None)
    if farmer_lat is None or farmer_lon is None:
        d_coords = resolve_district_coords(user.district)
        if d_coords:
            farmer_lat, farmer_lon = d_coords
    nearby_mandis = get_nearby_mandis(
        user_lat=farmer_lat,
        user_lon=farmer_lon,
        district=None if (farmer_lat is not None and farmer_lon is not None) else user.district,
        include_demo=False,
        max_results=4,
    )

    recent_offers = (
        BuyerOffer.query.filter_by(is_demo=False, status="active", verification_status="approved")
        .order_by(BuyerOffer.updated_at.desc())
        .limit(4)
        .all()
    )
    unread_notifs = Notification.query.filter_by(user_id=user.id, is_read=False).count()

    return render_template(
        "farmer/dashboard.html",
        user=user,
        weather=weather,
        active_crops=active_crops,
        recent_scans=recent_scans,
        risk=risk,
        mandi_highlights=mandi_highlights,
        nearby_mandis=nearby_mandis,
        has_mandi_coords=(farmer_lat is not None and farmer_lon is not None),
        recent_offers=recent_offers,
        unread_notifs=unread_notifs,
    )


@farmer_bp.route("/crops", methods=["GET", "POST"])
@role_required("farmer")
def crops():
    """Crop Selection & Management (#5)."""
    user = g.current_user
    if request.method == "POST":
        action = request.form.get("action") or "add"
        if action == "add":
            crop_name = (request.form.get("crop_name") or "").strip()
            if not crop_name:
                flash("Crop name is required.", "error")
                return redirect(url_for("farmer.crops"))
            farm_id, farm_ok = _validate_owned_farm_id(user.id, request.form.get("farm_id", type=int))
            if not farm_ok:
                flash("Selected farm plot was not found in your account.", "error")
                return redirect(url_for("farmer.crops"))
            crop = FarmCrop(
                farmer_id=user.id,
                farm_id=farm_id,
                crop_name=crop_name,
                variety=(request.form.get("variety") or "").strip() or None,
                season=(request.form.get("season") or "kharif").strip(),
                sowing_date=(request.form.get("sowing_date") or "").strip() or None,
                growth_stage=(request.form.get("growth_stage") or "Vegetative").strip(),
                status="active",
                notes=(request.form.get("notes") or "").strip() or None,
                is_demo=bool(user.is_demo),
            )
            db.session.add(crop)
            log_farming_activity(user.id, "crop_added", f"Added crop: {crop_name}", crop.notes, farm_id=crop.farm_id, is_demo=bool(user.is_demo))
            db.session.commit()
            flash(translate("flash.crop_added"), "success")
        elif action == "update":
            crop_id = request.form.get("crop_id", type=int)
            crop = FarmCrop.query.filter_by(id=crop_id, farmer_id=user.id).first_or_404()
            crop.growth_stage = (request.form.get("growth_stage") or crop.growth_stage).strip()
            new_status = (request.form.get("status") or crop.status).strip()
            if new_status in {"planned", "active", "harvested"}:
                crop.status = new_status
            log_farming_activity(user.id, "crop_updated", f"Updated {crop.crop_name} ({crop.status} — {crop.growth_stage})", is_demo=bool(user.is_demo))
            db.session.commit()
            flash(translate("flash.crop_updated"), "success")
        return redirect(url_for("farmer.crops"))

    all_crops = FarmCrop.query.filter_by(farmer_id=user.id).order_by(FarmCrop.updated_at.desc()).all()
    return render_template("farmer/crops.html", user=user, crops=all_crops)


@farmer_bp.route("/disease-detect", methods=["GET", "POST"])
@role_required("farmer")
@limiter.limit("30 per hour")
def disease_detect():
    ensure_starter_disease_kb()
    lang = get_current_language()
    user = g.current_user
    farms = Farm.query.filter_by(farmer_id=user.id).all()
    active_crops = FarmCrop.query.filter_by(farmer_id=user.id, status="active").all()

    if request.method == "GET":
        return render_template("farmer/disease_detect.html", result=None, guidance=None, farms=farms, active_crops=active_crops)

    file_obj = request.files.get("plant_image")
    max_bytes = current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024
    validation, raw_bytes = validate_and_assess_image(
        file_obj,
        current_app.config["ALLOWED_IMAGE_EXTENSIONS"],
        max_bytes,
    )
    if not validation.valid or raw_bytes is None:
        flash(validation.error_message or "Invalid image upload.", "error")
        return render_template("farmer/disease_detect.html", result=None, guidance=None, farms=farms, active_crops=active_crops), 400

    inference = run_plant_disease_inference(
        raw_bytes=raw_bytes,
        model_path=current_app.config.get("YOLO_MODEL_PATH", ""),
        class_map_path=current_app.config.get("YOLO_CLASS_MAP_PATH", ""),
        remote_url=current_app.config.get("YOLO_REMOTE_URL", ""),
        remote_token=current_app.config.get("YOLO_REMOTE_TOKEN", ""),
        confidence_threshold=current_app.config.get("YOLO_CONFIDENCE_THRESHOLD", 0.55),
        uncertain_threshold=current_app.config.get("YOLO_UNCERTAIN_THRESHOLD", 0.35),
        demo_mode=False,
    )
    if not inference.get("ok"):
        flash(inference.get("error", "Inference unavailable."), "warning")
        return render_template("farmer/disease_detect.html", result=None, guidance=None, farms=farms, active_crops=active_crops), 503

    farm_id, farm_ok = _validate_owned_farm_id(user.id, request.form.get("farm_id", type=int))
    if not farm_ok:
        flash("Selected farm plot was not found in your account.", "error")
        return render_template("farmer/disease_detect.html", result=None, guidance=None, farms=farms, active_crops=active_crops), 400

    req_crop_id = request.form.get("farm_crop_id", type=int)
    selected_crop = FarmCrop.query.filter_by(id=req_crop_id, farmer_id=user.id).first() if req_crop_id else None
    if selected_crop and not farm_id:
        farm_id = selected_crop.farm_id

    saved_name = save_uploaded_image(raw_bytes, current_app.config["UPLOAD_FOLDER"], file_obj.filename or "leaf.jpg")
    analysis = DiseaseAnalysis(
        user_id=user.id,
        farm_id=farm_id,
        image_filename=saved_name,
        image_quality_status=validation.quality_status,
        image_quality_notes=" | ".join(validation.quality_notes or []) or None,
        predicted_class=inference.get("predicted_class"),
        confidence=inference.get("confidence"),
        top_predictions_json=json.dumps(inference.get("top_predictions", [])),
        status=inference["status"],
        inference_mode=inference["inference_mode"],
        is_demo=bool(inference["is_demo"] or user.is_demo),
    )
    db.session.add(analysis)
    log_farming_activity(
        user.id,
        "scan",
        f"Plant scan: {inference.get('display_label')}",
        f"Confidence: {round((inference.get('confidence') or 0) * 100, 1)}%",
        is_demo=analysis.is_demo,
    )
    db.session.commit()

    guidance = lookup_disease_guidance(inference.get("predicted_class"), lang) if inference["status"] in ("identified", "demo") else None

    # Automatic workflow: Weather -> Treatment & Recovery Plan -> Disease Risk -> Notifications
    weather = get_weather_for_district(
        district=user.district,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
    )
    crop_label = selected_crop.crop_name if selected_crop else (guidance.get("crop_name") if guidance else None)
    auto_plan = create_treatment_plan_from_analysis(
        user.id,
        analysis,
        lang=lang,
        weather=weather,
        crop_name=crop_label,
        farm_crop_id=selected_crop.id if selected_crop else None,
        gemini_api_key=current_app.config.get("GEMINI_API_KEY", ""),
    )
    if auto_plan:
        create_notification(
            user_id=user.id,
            category="farming_recommendation",
            severity="info",
            title=auto_plan.title,
            message="Recovery plan updated automatically from your latest plant scan.",
            link_url=url_for("farmer.treatment_planner"),
            source_label=auto_plan.source_reference,
            is_demo=auto_plan.is_demo,
            dedupe_hours=12,
        )

    recent_scans = DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).limit(5).all()
    risk = assess_disease_risk(user, weather, active_crops, recent_scans, lang=lang, dispatch_notifications=True)
    db.session.commit()

    return render_template(
        "farmer/disease_detect.html",
        result=inference,
        validation=validation,
        analysis=analysis,
        guidance=guidance,
        auto_plan=auto_plan,
        risk=risk,
        farms=farms,
        active_crops=active_crops,
    )


@farmer_bp.route("/treatment-planner")
@role_required("farmer")
def treatment_planner():
    """AI Treatment & Recovery Planner (#8)."""
    plans = TreatmentPlan.query.filter_by(user_id=g.current_user.id).order_by(TreatmentPlan.created_at.desc()).all()
    parsed = [(p, json.loads(p.steps_json)) for p in plans]
    return render_template("farmer/treatment_planner.html", plans=parsed)


@farmer_bp.route("/treatment-planner/create/<int:analysis_id>", methods=["POST"])
@role_required("farmer")
def create_treatment_plan(analysis_id: int):
    user = g.current_user
    analysis = DiseaseAnalysis.query.filter_by(id=analysis_id, user_id=user.id).first_or_404()
    lang = get_current_language()
    weather = get_weather_for_district(
        district=user.district,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
    )
    plan = create_treatment_plan_from_analysis(
        user.id,
        analysis,
        lang=lang,
        weather=weather,
        gemini_api_key=current_app.config.get("GEMINI_API_KEY", ""),
    )
    if not plan:
        flash("Treatment plan cannot be created for uncertain or healthy scans.", "info")
        return redirect(url_for("farmer.treatment_planner"))

    create_notification(
        user_id=user.id,
        category="farming_recommendation",
        severity="info",
        title=plan.title,
        message="Follow Day 1 containment steps and re-scan after recovery.",
        link_url=url_for("farmer.treatment_planner"),
        source_label=plan.source_reference,
        is_demo=plan.is_demo,
        dedupe_hours=12,
        commit=True,
    )
    flash("Recovery plan created.", "success")
    return redirect(url_for("farmer.treatment_planner"))


@farmer_bp.route("/treatment-planner/<int:plan_id>/step/<int:step_idx>", methods=["POST"])
@role_required("farmer")
def toggle_plan_step(plan_id: int, step_idx: int):
    plan = TreatmentPlan.query.filter_by(id=plan_id, user_id=g.current_user.id).first_or_404()
    steps = json.loads(plan.steps_json)
    if 0 <= step_idx < len(steps):
        steps[step_idx]["done"] = not bool(steps[step_idx].get("done"))
        plan.steps_json = json.dumps(steps, ensure_ascii=False)
        plan.status = "completed" if all(s.get("done") for s in steps) else "active"
        log_farming_activity(
            g.current_user.id,
            "treatment_step",
            f"Updated recovery step ({steps[step_idx]['day']}) for {plan.title}",
            is_demo=plan.is_demo,
        )
        db.session.commit()
    return redirect(url_for("farmer.treatment_planner"))


@farmer_bp.route("/risk-warnings")
@role_required("farmer")
def risk_warnings():
    """Disease Risk & Early Warning System (#9)."""
    from app.models.agriculture import DiseaseRiskAlert

    user = g.current_user
    lang = get_current_language()
    weather = get_weather_for_district(
        district=user.district,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
    )
    active_crops = FarmCrop.query.filter_by(farmer_id=user.id, status="active").all()
    recent_scans = DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).limit(5).all()
    risk = assess_disease_risk(user, weather, active_crops, recent_scans, lang=lang, dispatch_notifications=True)
    db.session.commit()

    active_alerts = (
        DiseaseRiskAlert.query.filter_by(user_id=user.id, status="active")
        .order_by(DiseaseRiskAlert.updated_at.desc())
        .all()
    )
    parsed_alerts = []
    for alert in active_alerts:
        try:
            wf = json.loads(alert.weather_factors_json or "{}")
        except ValueError:
            wf = {}
        parsed_alerts.append((alert, wf))

    return render_template(
        "farmer/risk_warnings.html",
        risk=risk,
        weather=weather,
        active_crops=active_crops,
        recent_scans=recent_scans,
        parsed_alerts=parsed_alerts,
    )


@farmer_bp.route("/weather")
@role_required("farmer")
def weather_view():
    """Dedicated Weather, 24h/7-Day Forecast & Farming Alerts screen (#13-#16)."""
    user = g.current_user
    lang = get_current_language()
    raw_district = (request.args.get("district") or "").strip()
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    selected_district = raw_district or ("" if has_gps else (user.district or "Anand"))
    force_refresh = request.args.get("refresh") == "1"

    weather = get_weather_for_district(
        district=selected_district or None,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
        lat=lat if has_gps else None,
        lon=lon if has_gps else None,
        lang=lang,
        force_refresh=force_refresh,
    )
    alerts = evaluate_weather_alerts(weather, lang=lang)
    district_options = sorted({name.title() for name in DISTRICT_COORDS.keys()})
    return render_template(
        "farmer/weather.html",
        weather=weather,
        alerts=alerts,
        selected_district=selected_district or weather.get("district", ""),
        district_options=district_options,
        has_gps=has_gps,
        lat=round(lat, 4) if has_gps else "",
        lon=round(lon, 4) if has_gps else "",
    )


@farmer_bp.route("/api/weather")
@role_required("farmer")
@limiter.limit("30 per minute")
def weather_api():
    """Secure backend JSON API returning live Open-Meteo weather + alerts without exposing secrets."""
    user = g.current_user
    lang = get_current_language()
    raw_district = (request.args.get("district") or "").strip()
    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    has_gps = lat is not None and lon is not None and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0
    force_refresh = request.args.get("refresh") == "1"

    weather = get_weather_for_district(
        district=raw_district or (None if has_gps else (user.district or "Anand")),
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
        lat=lat if has_gps else None,
        lon=lon if has_gps else None,
        lang=lang,
        force_refresh=force_refresh,
    )
    alerts = evaluate_weather_alerts(weather, lang=lang)
    status_code = 200 if weather.get("available") else 503
    return jsonify({"weather": weather, "alerts": alerts}), status_code


@farmer_bp.route("/uploads/<path:filename>")
@role_required("farmer")
def uploaded_image(filename: str):
    record = DiseaseAnalysis.query.filter_by(image_filename=filename, user_id=g.current_user.id).first()
    if not record:
        abort(404)
    upload_path = Path(current_app.config["UPLOAD_FOLDER"])
    if not (upload_path / filename).is_file():
        abort(404)
    return send_from_directory(upload_path, filename)


@farmer_bp.route("/crop-recommend", methods=["GET", "POST"])
@role_required("farmer")
def crop_recommend():
    lang = get_current_language()
    user = g.current_user
    output = None

    if request.method == "POST":
        def _opt_float(name: str) -> float | None:
            raw = (request.form.get(name) or "").strip()
            if not raw:
                return None
            try:
                return float(raw)
            except ValueError:
                return None

        inputs = {
            "district": (request.form.get("district") or user.district or "Anand").strip(),
            "season": (request.form.get("season") or "kharif").strip().lower(),
            "soil_type": (request.form.get("soil_type") or "loamy").strip().lower(),
            "ph": _opt_float("ph"),
            "nitrogen": _opt_float("nitrogen"),
            "phosphorus": _opt_float("phosphorus"),
            "potassium": _opt_float("potassium"),
            "temperature": _opt_float("temperature"),
            "humidity": _opt_float("humidity"),
            "rainfall": _opt_float("rainfall"),
            "water_availability": (request.form.get("water_availability") or "moderate").strip().lower(),
            "preferred_crop": (request.form.get("preferred_crop") or "").strip(),
        }
        reading_source = (request.form.get("reading_source") or "user_estimated").strip()
        if reading_source not in {"measured", "user_estimated", "simulated"}:
            reading_source = "user_estimated"

        range_errors: list[str] = []
        if inputs["ph"] is not None and not (0.0 <= inputs["ph"] <= 14.0):
            range_errors.append("Soil pH must be between 0 and 14.")
        if inputs["humidity"] is not None and not (0.0 <= inputs["humidity"] <= 100.0):
            range_errors.append("Humidity must be between 0% and 100%.")
        for nutrient in ("nitrogen", "phosphorus", "potassium", "rainfall"):
            if inputs[nutrient] is not None and inputs[nutrient] < 0:
                range_errors.append(f"{nutrient.capitalize()} cannot be negative.")
        if inputs["temperature"] is not None and not (-10.0 <= inputs["temperature"] <= 60.0):
            range_errors.append("Temperature must be between -10°C and 60°C.")

        if range_errors:
            for err in range_errors:
                flash(err, "error")
            return render_template("farmer/crop_recommend.html", user=user, output=None), 400

        input_sources = {"soil_and_npk": reading_source, "weather_and_season": "user_entered"}
        output = recommend_crops(inputs, input_sources, lang=lang)

        rec = CropRecommendation(
            user_id=user.id,
            district=inputs["district"],
            season=inputs["season"],
            soil_type=inputs["soil_type"],
            ph=inputs["ph"],
            nitrogen=inputs["nitrogen"],
            phosphorus=inputs["phosphorus"],
            potassium=inputs["potassium"],
            temperature=inputs["temperature"],
            humidity=inputs["humidity"],
            rainfall=inputs["rainfall"],
            water_availability=inputs["water_availability"],
            input_sources_json=json.dumps(input_sources),
            recommendations_json=json.dumps(output["suggestions"]),
            is_demo=bool(user.is_demo or reading_source == "simulated"),
        )
        db.session.add(rec)
        top_crop = output["suggestions"][0]["crop_name"] if output["suggestions"] else "Crop Plan"
        log_farming_activity(
            user.id,
            "crop_rec",
            f"Generated crop recommendations ({inputs['season']} — {inputs['district']})",
            f"Top fit: {top_crop} ({reading_source})",
            is_demo=rec.is_demo,
        )
        create_notification(
            user_id=user.id,
            category="farming_recommendation",
            severity="info",
            title=f"Crop Advisor Suggestion: {top_crop}",
            message=f"Generated for {inputs['district']} ({inputs['season']}, source: {reading_source}).",
            link_url=url_for("farmer.crop_recommend"),
            source_label="Smart Crop Advisor",
            is_demo=rec.is_demo,
            dedupe_hours=0,
        )
        db.session.commit()

    return render_template("farmer/crop_recommend.html", user=user, output=output)


@farmer_bp.route("/copilot")
@role_required("farmer")
def copilot():
    user = g.current_user
    lang = get_current_language()

    weather = get_weather_for_district(
        district=user.district,
        provider_name=current_app.config["WEATHER_PROVIDER"],
        ttl_minutes=current_app.config["WEATHER_CACHE_TTL_MINUTES"],
        api_key=current_app.config.get("OPENWEATHER_API_KEY", ""),
        demo_mode=False,
    )
    latest_scan = DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).first()
    latest_rec = CropRecommendation.query.filter_by(user_id=user.id).order_by(CropRecommendation.created_at.desc()).first()
    active_crops = FarmCrop.query.filter_by(farmer_id=user.id, status="active").all()
    active_plans = TreatmentPlan.query.filter_by(user_id=user.id, status="active").order_by(TreatmentPlan.created_at.desc()).all()

    plan = build_daily_copilot_plan(
        user,
        weather,
        latest_scan,
        latest_rec,
        active_crops=active_crops,
        active_plans=active_plans,
        lang=lang,
    )
    return render_template("farmer/copilot.html", plan=plan, weather=weather)


@farmer_bp.route("/assistant", methods=["GET", "POST"])
@role_required("farmer")
@limiter.limit("30 per hour")
def knowledge_assistant():
    """Smart Farm Knowledge Assistant (#12)."""
    ensure_starter_knowledge_articles()
    lang = get_current_language()
    question = ""
    response = None

    if request.method == "POST":
        question = (request.form.get("question") or "").strip()[:500]
        if question:
            response = answer_knowledge_question(
                question,
                lang=lang,
                gemini_api_key=current_app.config.get("GEMINI_API_KEY", ""),
            )

    articles = KnowledgeArticle.query.filter_by(is_active=True).order_by(KnowledgeArticle.category.asc()).all()
    curated = []
    for art in articles:
        title, _ = localized_field(art, "title", lang)
        ans, fb = localized_field(art, "answer", lang)
        curated.append({"category": art.category, "title": title, "answer": ans, "source": art.source_reference, "has_fallback": fb})

    return render_template("farmer/assistant.html", question=question, response=response, curated=curated)


@farmer_bp.route("/history", methods=["GET", "POST"])
@role_required("farmer")
def history():
    """History & Reports hub (#46-#50) with manual activity logging and enquiry replies."""
    user = g.current_user
    if request.method == "POST":
        action = request.form.get("action") or "log_activity"
        if action == "log_activity":
            title = (request.form.get("title") or "").strip()
            details = (request.form.get("details") or "").strip() or None
            if len(title) >= 3:
                log_farming_activity(user.id, "manual_log", title, details, is_demo=bool(user.is_demo), commit=True)
                flash("Farming activity logged.", "success")
        elif action == "reply_enquiry":
            enq_id = request.form.get("enquiry_id", type=int)
            body = (request.form.get("body") or "").strip()
            enq = Enquiry.query.filter_by(id=enq_id, sender_id=user.id).first_or_404()
            if len(body) >= 3:
                db.session.add(EnquiryMessage(enquiry_id=enq.id, author_id=user.id, body=body, is_demo=enq.is_demo))
                enq.status = "open"
                create_notification(
                    user_id=enq.target_user_id,
                    category="enquiry",
                    severity="info",
                    title=f"Follow-up from {user.full_name}",
                    message=body[:180],
                    link_url=url_for("buyer.enquiries" if enq.target_role == "buyer" else "shop.enquiries"),
                    source_label="Enquiry Thread",
                    is_demo=enq.is_demo,
                    dedupe_hours=0,
                )
                db.session.commit()
                flash(translate("flash.reply_sent"), "success")
        return redirect(url_for("farmer.history"))

    page = max(1, request.args.get("page", 1, type=int))
    scans_page = DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).paginate(page=page, per_page=10, error_out=False)
    recs = CropRecommendation.query.filter_by(user_id=user.id).order_by(CropRecommendation.created_at.desc()).limit(20).all()
    activities = FarmingActivity.query.filter_by(user_id=user.id).order_by(FarmingActivity.created_at.desc()).limit(30).all()
    enquiries = Enquiry.query.filter_by(sender_id=user.id).order_by(Enquiry.created_at.desc()).limit(25).all()

    return render_template(
        "farmer/history.html",
        scans_page=scans_page,
        recs=recs,
        activities=activities,
        enquiries=enquiries,
    )


@farmer_bp.route("/history/<int:analysis_id>")
@role_required("farmer")
def analysis_report(analysis_id: int):
    analysis = DiseaseAnalysis.query.filter_by(id=analysis_id, user_id=g.current_user.id).first_or_404()
    lang = get_current_language()
    guidance = (
        lookup_disease_guidance(analysis.predicted_class, lang)
        if analysis.status in ("identified", "demo")
        else None
    )
    top_preds = json.loads(analysis.top_predictions_json) if analysis.top_predictions_json else []
    return render_template("farmer/report.html", analysis=analysis, guidance=guidance, top_preds=top_preds)


@farmer_bp.route("/history/<int:analysis_id>/delete", methods=["POST"])
@role_required("farmer")
def delete_analysis(analysis_id: int):
    analysis = DiseaseAnalysis.query.filter_by(id=analysis_id, user_id=g.current_user.id).first_or_404()
    db.session.delete(analysis)
    db.session.commit()
    flash("Analysis record deleted from your history.", "info")
    return redirect(url_for("farmer.history"))


@farmer_bp.route("/reports/export/<kind>")
@role_required("farmer")
def export_csv(kind: str):
    """Downloadable CSV user reports for scans, crops, or farming activities (#50)."""
    user = g.current_user
    buf = io.StringIO()
    writer = csv.writer(buf)

    if kind == "scans":
        writer.writerow(["ID", "Predicted Class", "Confidence", "Status", "Inference Mode", "Demo Data", "Created UTC"])
        for row in DiseaseAnalysis.query.filter_by(user_id=user.id).order_by(DiseaseAnalysis.created_at.desc()).all():
            writer.writerow([row.id, _csv_safe(row.predicted_class or "uncertain"), row.confidence or 0, _csv_safe(row.status), _csv_safe(row.inference_mode), row.is_demo, row.created_at])
    elif kind == "activities":
        writer.writerow(["ID", "Type", "Title", "Details", "Demo Data", "Created UTC"])
        for row in FarmingActivity.query.filter_by(user_id=user.id).order_by(FarmingActivity.created_at.desc()).all():
            writer.writerow([row.id, _csv_safe(row.activity_type), _csv_safe(row.title), _csv_safe(row.details or ""), row.is_demo, row.created_at])
    elif kind == "recommendations":
        writer.writerow(["ID", "District", "Season", "Soil Type", "pH", "Input Sources", "Demo Data", "Created UTC"])
        for row in CropRecommendation.query.filter_by(user_id=user.id).order_by(CropRecommendation.created_at.desc()).all():
            writer.writerow([row.id, _csv_safe(row.district), _csv_safe(row.season), _csv_safe(row.soil_type), row.ph, _csv_safe(row.input_sources_json), row.is_demo, row.created_at])
    else:
        abort(404)

    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=agritech_{kind}_report.csv"},
    )

