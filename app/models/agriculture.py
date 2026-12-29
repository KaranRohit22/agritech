"""Agriculture AI, treatment plans, knowledge base, weather, and mandi price models."""

from __future__ import annotations

from app.extensions import db
from app.models.user import utcnow


class DiseaseKnowledge(db.Model):
    """Verified disease explanations and safe treatment guidance in EN, HI, and GU."""

    __tablename__ = "diseases_kb"

    id = db.Column(db.Integer, primary_key=True)
    class_key = db.Column(db.String(140), unique=True, nullable=False, index=True)
    crop_name = db.Column(db.String(100), nullable=False, index=True)

    disease_name_en = db.Column(db.String(160), nullable=False)
    disease_name_hi = db.Column(db.String(160), nullable=True)
    disease_name_gu = db.Column(db.String(160), nullable=True)

    summary_en = db.Column(db.Text, nullable=False)
    summary_hi = db.Column(db.Text, nullable=True)
    summary_gu = db.Column(db.Text, nullable=True)

    symptoms_en = db.Column(db.Text, nullable=False)
    symptoms_hi = db.Column(db.Text, nullable=True)
    symptoms_gu = db.Column(db.Text, nullable=True)

    immediate_steps_en = db.Column(db.Text, nullable=False)
    immediate_steps_hi = db.Column(db.Text, nullable=True)
    immediate_steps_gu = db.Column(db.Text, nullable=True)

    prevention_en = db.Column(db.Text, nullable=False)
    prevention_hi = db.Column(db.Text, nullable=True)
    prevention_gu = db.Column(db.Text, nullable=True)

    verified_treatment_en = db.Column(db.Text, nullable=True)
    verified_treatment_hi = db.Column(db.Text, nullable=True)
    verified_treatment_gu = db.Column(db.Text, nullable=True)

    safety_warnings_en = db.Column(db.Text, nullable=True)
    safety_warnings_hi = db.Column(db.Text, nullable=True)
    safety_warnings_gu = db.Column(db.Text, nullable=True)

    severity_guidance = db.Column(db.String(40), nullable=True)  # low, moderate, high, unknown
    source_reference = db.Column(db.String(255), nullable=False)
    last_reviewed_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class DiseaseAnalysis(db.Model):
    """Persisted plant disease scan result with quality, confidence, and mode metadata."""

    __tablename__ = "disease_analyses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="SET NULL"), nullable=True)
    image_filename = db.Column(db.String(180), nullable=False)
    image_quality_status = db.Column(db.String(30), nullable=False, default="ok")
    image_quality_notes = db.Column(db.String(255), nullable=True)

    predicted_class = db.Column(db.String(140), nullable=True, index=True)
    confidence = db.Column(db.Float, nullable=True)
    top_predictions_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="uncertain")  # identified, uncertain, demo
    inference_mode = db.Column(db.String(30), nullable=False, default="yolo11m")
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", foreign_keys=[user_id])


class TreatmentPlan(db.Model):
    """Structured multi-day AI Treatment & Recovery Planner linked to a disease scan (#8)."""

    __tablename__ = "treatment_plans"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey("disease_analyses.id", ondelete="SET NULL"), nullable=True)
    farm_crop_id = db.Column(db.Integer, db.ForeignKey("farm_crops.id", ondelete="SET NULL"), nullable=True)
    disease_key = db.Column(db.String(140), nullable=False)
    title = db.Column(db.String(180), nullable=False)
    steps_json = db.Column(db.Text, nullable=False)
    source_reference = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # active, completed
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    analysis = db.relationship("DiseaseAnalysis", foreign_keys=[analysis_id])
    farm_crop = db.relationship("FarmCrop", foreign_keys=[farm_crop_id])


class CropRecommendation(db.Model):
    """Saved crop recommendation session recording exact input provenance and assumptions."""

    __tablename__ = "crop_recommendations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    district = db.Column(db.String(80), nullable=False)
    season = db.Column(db.String(40), nullable=True)
    soil_type = db.Column(db.String(60), nullable=True)
    ph = db.Column(db.Float, nullable=True)
    nitrogen = db.Column(db.Float, nullable=True)
    phosphorus = db.Column(db.Float, nullable=True)
    potassium = db.Column(db.Float, nullable=True)
    temperature = db.Column(db.Float, nullable=True)
    humidity = db.Column(db.Float, nullable=True)
    rainfall = db.Column(db.Float, nullable=True)
    water_availability = db.Column(db.String(40), nullable=True)

    input_sources_json = db.Column(db.Text, nullable=False)
    recommendations_json = db.Column(db.Text, nullable=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class WeatherCache(db.Model):
    """Cached live + forecast weather payload with explicit provenance and expiry."""

    __tablename__ = "weather_cache"

    id = db.Column(db.Integer, primary_key=True)
    location_key = db.Column(db.String(120), unique=True, nullable=False, index=True)
    district = db.Column(db.String(80), nullable=False)
    provider = db.Column(db.String(80), nullable=False)
    forecast_period = db.Column(db.String(80), nullable=False)
    payload_json = db.Column(db.Text, nullable=False)
    fetched_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)


class MandiPriceCache(db.Model):
    """Latest cached government mandi prices with normalized units."""

    __tablename__ = "mandi_prices_cache"

    id = db.Column(db.Integer, primary_key=True)
    commodity = db.Column(db.String(100), nullable=False, index=True)
    variety = db.Column(db.String(100), nullable=True)
    market_name = db.Column(db.String(120), nullable=False)
    district = db.Column(db.String(80), nullable=False, index=True)
    state = db.Column(db.String(80), nullable=False, default="Gujarat")
    min_price = db.Column(db.Float, nullable=True)
    max_price = db.Column(db.Float, nullable=True)
    modal_price = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(30), nullable=False, default="₹/quintal")
    price_date = db.Column(db.String(30), nullable=False)
    source = db.Column(db.String(80), nullable=False, default="AGMARKNET")
    update_frequency = db.Column(db.String(40), nullable=False, default="Daily")
    fetched_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)


class MandiPriceHistory(db.Model):
    """Historical mandi price points for time-series price trend visualization (#21)."""

    __tablename__ = "mandi_price_history"

    id = db.Column(db.Integer, primary_key=True)
    commodity = db.Column(db.String(100), nullable=False, index=True)
    district = db.Column(db.String(80), nullable=False, index=True)
    market_name = db.Column(db.String(120), nullable=False)
    modal_price = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(30), nullable=False, default="₹/quintal")
    price_date = db.Column(db.String(20), nullable=False, index=True)
    source = db.Column(db.String(80), nullable=False, default="AGMARKNET")
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    recorded_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class KnowledgeArticle(db.Model):
    """Curated multilingual Smart Farm Knowledge Assistant FAQ/guide entries (#12)."""

    __tablename__ = "knowledge_articles"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(120), unique=True, nullable=False, index=True)
    category = db.Column(db.String(60), nullable=False, index=True)  # soil, pests, seeds, storage, market
    crop_name = db.Column(db.String(80), nullable=True, index=True)
    title_en = db.Column(db.String(200), nullable=False)
    title_hi = db.Column(db.String(200), nullable=True)
    title_gu = db.Column(db.String(200), nullable=True)
    answer_en = db.Column(db.Text, nullable=False)
    answer_hi = db.Column(db.Text, nullable=True)
    answer_gu = db.Column(db.Text, nullable=True)
    source_reference = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class DiseaseRiskAlert(db.Model):
    """Persisted disease-specific environmental risk evaluation linked to scans & weather (#9)."""

    __tablename__ = "disease_risk_alerts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    analysis_id = db.Column(db.Integer, db.ForeignKey("disease_analyses.id", ondelete="SET NULL"), nullable=True, index=True)
    farm_crop_id = db.Column(db.Integer, db.ForeignKey("farm_crops.id", ondelete="SET NULL"), nullable=True)
    disease_key = db.Column(db.String(140), nullable=False, index=True)
    disease_name = db.Column(db.String(180), nullable=False)
    crop_name = db.Column(db.String(100), nullable=True)
    risk_level = db.Column(db.String(20), nullable=False, default="low", index=True)  # low, moderate, high, critical
    risk_score = db.Column(db.Integer, nullable=False, default=0)
    reason = db.Column(db.Text, nullable=False)
    weather_factors_json = db.Column(db.Text, nullable=False, default="{}")
    preventive_action = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # active, resolved
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    analysis = db.relationship("DiseaseAnalysis", foreign_keys=[analysis_id])
    farm_crop = db.relationship("FarmCrop", foreign_keys=[farm_crop_id])

