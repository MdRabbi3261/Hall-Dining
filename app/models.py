from datetime import datetime, date
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import Enum, Numeric, CheckConstraint, UniqueConstraint
from .extensions import db

Role = Enum("STUDENT", "TEACHER", "SUPERVISOR", name="role")
OrderStatus = Enum("PENDING", "PAID", "PREPARING", "READY", "COMPLETED", "CANCELLED", name="order_status")
PaymentStatus = Enum("PENDING", "SUCCEEDED", "FAILED", "CANCELLED", name="payment_status")
TokenStatus = Enum("ACTIVE", "USED", "LISTED", "CANCELLED", "EXPIRED", name="token_status")

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_code = db.Column(db.String(20), unique=True, index=True)  # NEW
    email = db.Column(db.String(190), unique=True, index=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30))
    hall = db.Column(db.String(120))
    role = db.Column(Role, default="STUDENT", nullable=False)
    locale = db.Column(db.String(5), default="en")
    avatar_path = db.Column(db.String(255))  # NEW
    wallet_balance = db.Column(Numeric(10,2), nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    orders = db.relationship("Order", back_populates="user", cascade="all,delete-orphan")
    tokens = db.relationship("Token", back_populates="user")

    def set_password(self, pw): self.password_hash = generate_password_hash(pw)
    def check_password(self, pw): return check_password_hash(self.password_hash, pw)

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name_en = db.Column(db.String(120), nullable=False)
    name_bn = db.Column(db.String(120), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    items = db.relationship("FoodItem", back_populates="category", cascade="all,delete")

class FoodItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=False)
    name_en = db.Column(db.String(120), nullable=False)
    name_bn = db.Column(db.String(120), nullable=False)
    description_en = db.Column(db.Text)
    description_bn = db.Column(db.Text)
    price = db.Column(Numeric(10,2), nullable=False)
    image_path = db.Column(db.String(255))
    is_available = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    category = db.relationship("Category", back_populates="items")
    order_items = db.relationship("OrderItem", back_populates="food_item")

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    status = db.Column(OrderStatus, default="PENDING", nullable=False)
    payment_status = db.Column(PaymentStatus, default="PENDING", nullable=False)
    payment_method = db.Column(db.String(20))  # ONLINE | MANUAL
    total = db.Column(Numeric(10,2), nullable=False)
    meal_date = db.Column(db.Date)
    time_slot = db.Column(db.String(20))  # LUNCH | DINNER
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship("User", back_populates="orders")
    items = db.relationship("OrderItem", back_populates="order", cascade="all,delete-orphan")
    invoice = db.relationship("Invoice", uselist=False, back_populates="order", cascade="all,delete")
    payment = db.relationship("Payment", uselist=False, back_populates="order", cascade="all,delete")
    tokens = db.relationship("Token", back_populates="order", cascade="all,delete")

class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    food_item_id = db.Column(db.Integer, db.ForeignKey("food_item.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(Numeric(10,2), nullable=False)
    preferences = db.Column(db.String(255))

    order = db.relationship("Order", back_populates="items")
    food_item = db.relationship("FoodItem", back_populates="order_items")

class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), unique=True, nullable=False)
    subtotal = db.Column(Numeric(10,2), nullable=False)
    tax = db.Column(Numeric(10,2), default=0)
    discount = db.Column(Numeric(10,2), default=0)
    total = db.Column(Numeric(10,2), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    order = db.relationship("Order", back_populates="invoice")

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), unique=True, nullable=False)
    provider = db.Column(db.String(30))  # MANUAL | SIMULATED | SSLCommerz (later)
    amount = db.Column(Numeric(10,2), nullable=False)
    currency = db.Column(db.String(10), default="BDT")
    status = db.Column(PaymentStatus, default="PENDING", nullable=False)
    provider_ref = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    order = db.relationship("Order", back_populates="payment")

class Token(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    meal_date = db.Column(db.Date, nullable=False)
    time_slot = db.Column(db.String(20), nullable=False)
    status = db.Column(TokenStatus, default="ACTIVE", nullable=False)
    preference = db.Column(db.String(50)) # e.g., CHICKEN / FISH / EGG
    qr_path = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    table_args = (
    
    )

    user = db.relationship("User", back_populates="tokens")
    order = db.relationship("Order", back_populates="tokens")
    listing = db.relationship("TokenListing", uselist=False, back_populates="token", cascade="all,delete")

class TokenListing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token_id = db.Column(db.Integer, db.ForeignKey("token.id"), unique=True, nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    price = db.Column(Numeric(10,2), nullable=False)
    status = db.Column(db.String(20), default="LISTED")  # LISTED | SOLD | CANCELLED
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    token = db.relationship("Token", back_populates="listing")
    seller = db.relationship("User", foreign_keys=[seller_id])

class TokenTransfer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token_id = db.Column(db.Integer, db.ForeignKey("token.id"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    price = db.Column(Numeric(10,2), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    token_id = db.Column(db.Integer, db.ForeignKey("token.id"))  # optional link to token
    meal_date = db.Column(db.Date, nullable=False)
    time_slot = db.Column(db.String(10), nullable=False)         # LUNCH or DINNER
    rating = db.Column(db.Integer, nullable=False)               # 0..10
    comments = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        # MySQL may ignore CHECK; we still validate in routes
        CheckConstraint("rating >= 0 AND rating <= 10", name="ck_feedback_rating_0_10"),
        UniqueConstraint("user_id", "meal_date", "time_slot", name="uq_feedback_user_date_slot"),
    )

class PasswordReset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    token = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)

class WalletTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    amount = db.Column(Numeric(10,2), nullable=False)  # +credit, -debit
    type = db.Column(db.String(20), nullable=False)    # TOPUP | PURCHASE | SALE | REFUND | ADJUSTMENT
    ref = db.Column(db.String(50))                     # e.g., listing:<id>, token:<id>
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (
        CheckConstraint("amount <> 0", name="ck_wallet_amount_nonzero"),
    )

class MealPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    day_of_week = db.Column(db.String(10), nullable=False) # SATURDAY..FRIDAY
    time_slot = db.Column(db.String(10), nullable=False) # LUNCH or DINNER
    items_text = db.Column(db.Text, nullable=False) # display text (comma-separated or paragraph)
    choices_text = db.Column(db.String(120)) # e.g., "CHICKEN|FISH" or "CHICKEN|EGG"
    price = db.Column(Numeric(10,2), nullable=False) # BDT
    note = db.Column(db.String(255)) # optional (e.g., "Rice & Lentils common")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
    UniqueConstraint("day_of_week", "time_slot", name="uq_mealplan_dow_slot"),
)
    
