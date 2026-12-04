"""User, role profile, farm, and crop selection models."""

from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db


def utcnow() -> datetime:
    """Return timezone-naive UTC datetime compatible with MySQL DATETIME and SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Core user account supporting Farmer, Buyer, Shop Owner, and Admin roles."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    role = db.Column(db.String(20), nullable=False, index=True)  # farmer, buyer, shop_owner, admin
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=True, index=True)
    phone = db.Column(db.String(30), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    preferred_language = db.Column(db.String(5), nullable=False, default="en")
    preferred_theme = db.Column(db.String(10), nullable=False, default="light")
    notifications_enabled = db.Column(db.Boolean, nullable=False, default=True)

    state = db.Column(db.String(80), nullable=False, default="Gujarat")
    district = db.Column(db.String(80), nullable=True, index=True)
    city_village = db.Column(db.String(100), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)

    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    last_login_at = db.Column(db.DateTime, nullable=True)

    farmer_profile = db.relationship("FarmerProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    buyer_profile = db.relationship(
        "BuyerProfile",
        back_populates="user",
        uselist=False,
        foreign_keys="BuyerProfile.user_id",
        cascade="all, delete-orphan",
    )
    shop_profile = db.relationship(
        "ShopProfile",
        back_populates="user",
        uselist=False,
        foreign_keys="ShopProfile.user_id",
        cascade="all, delete-orphan",
    )
    farms = db.relationship("Farm", back_populates="farmer", cascade="all, delete-orphan")
    farm_crops = db.relationship("FarmCrop", back_populates="farmer", cascade="all, delete-orphan")


class FarmerProfile(db.Model):
    """Extended profile details for Farmer accounts."""

    __tablename__ = "farmer_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    primary_crop = db.Column(db.String(100), nullable=True)
    experience_years = db.Column(db.Integer, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    user = db.relationship("User", back_populates="farmer_profile")


class Farm(db.Model):
    """Individual farm/plot record owned by a Farmer."""

    __tablename__ = "farms"

    id = db.Column(db.Integer, primary_key=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_name = db.Column(db.String(120), nullable=False)
    area_acres = db.Column(db.Float, nullable=True)
    soil_type = db.Column(db.String(60), nullable=True)
    irrigation_source = db.Column(db.String(60), nullable=True)
    primary_crops = db.Column(db.String(200), nullable=True)
    district = db.Column(db.String(80), nullable=True)
    city_village = db.Column(db.String(100), nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    farmer = db.relationship("User", back_populates="farms")
    crops = db.relationship("FarmCrop", back_populates="farm", cascade="all, delete-orphan")


class FarmCrop(db.Model):
    """Crop selection and lifecycle management per farmer/farm (#5)."""

    __tablename__ = "farm_crops"

    id = db.Column(db.Integer, primary_key=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    farm_id = db.Column(db.Integer, db.ForeignKey("farms.id", ondelete="SET NULL"), nullable=True, index=True)
    crop_name = db.Column(db.String(100), nullable=False, index=True)
    variety = db.Column(db.String(100), nullable=True)
    season = db.Column(db.String(30), nullable=True)  # kharif, rabi, summer
    sowing_date = db.Column(db.String(20), nullable=True)
    growth_stage = db.Column(db.String(60), nullable=False, default="Vegetative")
    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # planned, active, harvested
    notes = db.Column(db.Text, nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    farmer = db.relationship("User", back_populates="farm_crops")
    farm = db.relationship("Farm", back_populates="crops")


class BuyerProfile(db.Model):
    """Business details and verification status for Buyer accounts."""

    __tablename__ = "buyer_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    business_name = db.Column(db.String(140), nullable=False)
    contact_person = db.Column(db.String(120), nullable=True)
    district = db.Column(db.String(80), nullable=True, index=True)
    city_village = db.Column(db.String(100), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    verification_status = db.Column(db.String(30), nullable=False, default="pending_verification", index=True)
    verified_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="buyer_profile", foreign_keys=[user_id])


class ShopProfile(db.Model):
    """Shop details and verification status for Agricultural Shop Owner accounts."""

    __tablename__ = "shop_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    shop_name = db.Column(db.String(140), nullable=False)
    categories = db.Column(db.String(180), nullable=False, default="seeds,fertilizers,crop_care")
    district = db.Column(db.String(80), nullable=True, index=True)
    city_village = db.Column(db.String(100), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    public_phone = db.Column(db.String(30), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    verification_status = db.Column(db.String(30), nullable=False, default="pending_verification", index=True)
    verified_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="shop_profile", foreign_keys=[user_id])

