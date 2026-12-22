"""Marketplace models: buyer offers, shop products, and threaded enquiries."""

from __future__ import annotations

from app.extensions import db
from app.models.user import utcnow


class BuyerOffer(db.Model):
    """Local buyer purchase offer requiring Admin verification before public visibility."""

    __tablename__ = "buyer_offers"

    id = db.Column(db.Integer, primary_key=True)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    crop_name = db.Column(db.String(100), nullable=False, index=True)
    variety = db.Column(db.String(100), nullable=True)
    quantity = db.Column(db.Float, nullable=False)
    quantity_unit = db.Column(db.String(30), nullable=False, default="quintal")
    price_per_unit = db.Column(db.Float, nullable=False)
    price_unit = db.Column(db.String(30), nullable=False, default="₹/quintal")
    district = db.Column(db.String(80), nullable=False, index=True)
    city_village = db.Column(db.String(100), nullable=True)
    valid_until = db.Column(db.DateTime, nullable=False, index=True)
    notes = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # active, withdrawn, expired
    verification_status = db.Column(db.String(30), nullable=False, default="pending_verification", index=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(255), nullable=True)

    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    buyer = db.relationship("User", foreign_keys=[buyer_id])


class ShopProduct(db.Model):
    """Agricultural input listing (seeds, fertilizers, crop-care) managed by Shop Owners."""

    __tablename__ = "shop_products"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False, index=True)  # seeds, fertilizers, crop_care
    product_name = db.Column(db.String(140), nullable=False, index=True)
    brand = db.Column(db.String(100), nullable=True)
    crop_use_notes = db.Column(db.Text, nullable=True)
    pack_size = db.Column(db.String(50), nullable=False)
    unit = db.Column(db.String(30), nullable=False, default="pack")
    price = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default="INR")
    availability_status = db.Column(db.String(30), nullable=False, default="in_stock")  # in_stock, limited, out_of_stock

    verification_status = db.Column(db.String(30), nullable=False, default="pending_verification", index=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(255), nullable=True)

    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    last_updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    shop = db.relationship("User", foreign_keys=[shop_id])


class Enquiry(db.Model):
    """Privacy-preserving enquiry sent by a Farmer to a Buyer or Shop Owner."""

    __tablename__ = "enquiries"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_role = db.Column(db.String(20), nullable=False)  # buyer, shop_owner
    offer_id = db.Column(db.Integer, db.ForeignKey("buyer_offers.id", ondelete="SET NULL"), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("shop_products.id", ondelete="SET NULL"), nullable=True)
    message = db.Column(db.Text, nullable=False)
    contact_preference = db.Column(db.String(120), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="open", index=True)  # open, responded, closed
    reply_message = db.Column(db.Text, nullable=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    sender = db.relationship("User", foreign_keys=[sender_id])
    target_user = db.relationship("User", foreign_keys=[target_user_id])
    messages = db.relationship("EnquiryMessage", back_populates="enquiry", cascade="all, delete-orphan")


class EnquiryMessage(db.Model):
    """Threaded follow-up messages inside a Farmer-Buyer or Farmer-Shop enquiry."""

    __tablename__ = "enquiry_messages"

    id = db.Column(db.Integer, primary_key=True)
    enquiry_id = db.Column(db.Integer, db.ForeignKey("enquiries.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    enquiry = db.relationship("Enquiry", back_populates="messages")
    author = db.relationship("User", foreign_keys=[author_id])


class ShopInventory(db.Model):
    """Real-time stock and pricing state per ShopProduct for atomic updates & auditing."""

    __tablename__ = "shop_inventories"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("shop_products.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    quantity = db.Column(db.Float, nullable=False, default=0.0)
    low_stock_threshold = db.Column(db.Float, nullable=False, default=5.0)
    unit = db.Column(db.String(30), nullable=False, default="pack")
    selling_price = db.Column(db.Float, nullable=False)
    stock_status = db.Column(db.String(30), nullable=False, default="in_stock", index=True)  # in_stock, limited, out_of_stock
    source_type = db.Column(db.String(30), nullable=False, default="owner_manual")  # owner_manual, csv_import, pos_sync
    last_updated = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    shop = db.relationship("User", foreign_keys=[shop_id])
    product = db.relationship("ShopProduct", backref=db.backref("inventory", uselist=False, cascade="all, delete-orphan"))


class StockHistory(db.Model):
    """Immutable audit trail of every stock quantity or status update."""

    __tablename__ = "stock_history"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("shop_products.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    change_type = db.Column(db.String(30), nullable=False, index=True)  # initial, restock, sale, adjustment, csv_import, pos_sync
    quantity_delta = db.Column(db.Float, nullable=False, default=0.0)
    quantity_before = db.Column(db.Float, nullable=False, default=0.0)
    quantity_after = db.Column(db.Float, nullable=False, default=0.0)
    note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    product = db.relationship("ShopProduct", backref=db.backref("stock_history", cascade="all, delete-orphan"))
    actor = db.relationship("User", foreign_keys=[actor_id])


