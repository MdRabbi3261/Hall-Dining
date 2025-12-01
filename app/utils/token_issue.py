# app/utils/token_issue.py

import secrets
from flask import current_app
from sqlalchemy import func

from ..extensions import db
from ..models import Order, Invoice, Token
from .qr import generate_qr
from .email import send_token_email


def _generate_unique_code(max_attempts: int = 5) -> str:
    """
    Generate a unique token code (hex, uppercased).
    Retries a few times in case of rare collisions.
    """
    for _ in range(max_attempts):
        code = secrets.token_hex(5).upper()
        exists = db.session.query(Token.id).filter(Token.code == code).first()
        if not exists:
            return code
    # As an extreme fallback, append a short random suffix
    return f"{secrets.token_hex(5).upper()}-{secrets.token_hex(2).upper()}"


def finalize_paid_order(order: Order, preference: str | None = None) -> None:
    """
    After an order is marked paid, issue exactly one ACTIVE meal token,
    respecting the per-user daily cap (MEAL_TOKEN_LIMIT per date+slot).
    Also creates an invoice if missing and emails the token QR.

    If the daily cap is already reached, the order stays paid but no token is issued.
    """
    # Ensure the order is attached to the current session
    if not db.session.get(Order, order.id):
        order = db.session.get(Order, order.id)

    # 0) Enforce daily cap: max N tokens per user per date+slot (ACTIVE/LISTED/USED)
    limit = int(current_app.config.get("MEAL_TOKEN_LIMIT", 4))
    existing_count = (
        db.session.query(func.count())
        .select_from(Token)
        .filter(
            Token.user_id == order.user_id,
            Token.meal_date == order.meal_date,
            Token.time_slot == order.time_slot,
            Token.status.in_(("ACTIVE", "LISTED", "USED")),
        )
        .scalar()
        or 0
    )
    if existing_count >= limit:
        current_app.logger.warning(
            f"Token issuance blocked: user {order.user_id} has {existing_count}/{limit} "
            f"{order.time_slot} token(s) for {order.meal_date}"
        )
        return

    # 1) Create invoice if not exists
    if not order.invoice:
        inv = Invoice(
            order_id=order.id,
            subtotal=order.total,
            tax=0,
            discount=0,
            total=order.total,
        )
        db.session.add(inv)

    # 2) Derive preference from order items if not explicitly provided
    if preference is None and getattr(order, "items", None):
        preference = next((oi.preferences for oi in order.items if oi.preferences), None)

    # 3) Create token with unique code + QR
    code = _generate_unique_code()
    qr_path = generate_qr(code)  # returns a relative static path

    token = Token(
        code=code,
        user_id=order.user_id,
        order_id=order.id,
        meal_date=order.meal_date,
        time_slot=order.time_slot,
        qr_path=qr_path,
        preference=(preference or None),
    )
    db.session.add(token)

    # Keep order marked as paid (idempotent if already set)
    order.status = "PAID"
    order.payment_status = "SUCCEEDED"

    db.session.commit()

    # 4) Email the token (don’t crash the flow if email fails)
    try:
        send_token_email(
            to_email=order.user.email,
            token_code=code,
            qr_rel_path=qr_path,
            meal_date=order.meal_date,
            time_slot=order.time_slot,
        )
    except Exception as e:
        current_app.logger.warning(f"Token email send failed for order {order.id}: {e}")