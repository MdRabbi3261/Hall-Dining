# app/blueprints/tokens/routes.py

from decimal import Decimal
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...models import Token, TokenListing, TokenTransfer, User, WalletTransaction
from ...utils.decorators import roles_required
from ...utils.timeutils import is_sale_window_open, is_token_expired, expire_due_tokens


bp = Blueprint("tokens", __name__, url_prefix="/tokens")


def _ensure_expirations():
    # Opportunistic expiry; safe to call frequently
    expire_due_tokens(db)


@bp.route("")
@login_required
def my_tokens():
    _ensure_expirations()
    tokens = (
        db.session.query(Token)
        .options(selectinload(Token.listing))
        .filter(Token.user_id == current_user.id)
        .order_by(Token.created_at.desc())
        .all()
    )
    listings = (
        db.session.query(TokenListing)
        .options(selectinload(TokenListing.token))
        .filter(TokenListing.seller_id == current_user.id)
        .order_by(TokenListing.created_at.desc())
        .all()
    )
    return render_template("tokens/my_tokens.html", tokens=tokens, listings=listings)


@bp.route("/market")
@login_required
def market():
    _ensure_expirations()
    meal_date = request.args.get("date")  # YYYY-MM-DD
    slot = request.args.get("slot")       # LUNCH/DINNER

    q = (
        db.session.query(TokenListing)
        .join(Token, TokenListing.token)
        .join(User, TokenListing.seller)
        .options(selectinload(TokenListing.token), selectinload(TokenListing.seller))
        .filter(TokenListing.status == "LISTED", Token.status == "LISTED")
        .order_by(TokenListing.created_at.desc())
    )
    if meal_date:
        from datetime import date as d
        try:
            d0 = d.fromisoformat(meal_date)
            q = q.filter(Token.meal_date == d0)
        except ValueError:
            pass
    if slot in ("LUNCH", "DINNER"):
        q = q.filter(Token.time_slot == slot)

    listings = [l for l in q.all() if is_sale_window_open(l.token)]
    return render_template("tokens/market.html", listings=listings)


@bp.route("/wallet")
@login_required
def wallet_view():
    txns = (
        db.session.query(WalletTransaction)
        .filter_by(user_id=current_user.id)
        .order_by(WalletTransaction.created_at.desc())
        .limit(50)
        .all()
    )
    return render_template("tokens/wallet.html", balance=current_user.wallet_balance, txns=txns)


@bp.route("/list/<int:token_id>", methods=["POST"])
@login_required
def list_token(token_id):
    _ensure_expirations()
    price_str = request.form.get("price")
    if not price_str:
        flash("Price required", "danger")
        return redirect(url_for("tokens.my_tokens"))
    try:
        price = Decimal(price_str).quantize(Decimal("0.01"))
    except Exception:
        flash("Invalid price", "danger")
        return redirect(url_for("tokens.my_tokens"))

    token = db.session.get(Token, token_id)
    if not token or token.user_id != current_user.id:
        flash("Invalid token", "danger")
        return redirect(url_for("tokens.my_tokens"))
    if token.status != "ACTIVE":
        flash("Only ACTIVE tokens can be listed", "warning")
        return redirect(url_for("tokens.my_tokens"))
    if not is_sale_window_open(token):
        flash("Sale window closed for this token", "warning")
        return redirect(url_for("tokens.my_tokens"))

    token.status = "LISTED"
    listing = TokenListing(token_id=token.id, seller_id=current_user.id, price=price, status="LISTED")
    db.session.add(listing)
    db.session.commit()
    flash("Token listed for sale", "success")
    return redirect(url_for("tokens.my_tokens"))


@bp.route("/cancel/<int:listing_id>")
@login_required
def cancel_listing(listing_id):
    _ensure_expirations()
    listing = db.session.get(TokenListing, listing_id)
    if not listing or listing.seller_id != current_user.id:
        return ("Forbidden", 403)
    if listing.status != "LISTED":
        flash("Listing not active", "info")
        return redirect(url_for("tokens.my_tokens"))
    listing.status = "CANCELLED"
    if listing.token.status == "LISTED":
        listing.token.status = "ACTIVE"
    db.session.commit()
    flash("Listing cancelled", "info")
    return redirect(url_for("tokens.my_tokens"))


@bp.route("/buy/<int:listing_id>", methods=["POST"])
@login_required
def buy(listing_id):
    _ensure_expirations()
    # Atomic purchase with balance transfer
    with db.session.begin():
        listing = (
            db.session.query(TokenListing)
            .options(selectinload(TokenListing.token), selectinload(TokenListing.seller))
            .with_for_update()
            .filter(TokenListing.id == listing_id)
            .one_or_none()
        )
        if not listing or listing.status != "LISTED":
            flash("Listing not available", "danger")
            return redirect(url_for("tokens.market"))

        token = listing.token
        seller = listing.seller
        buyer = db.session.get(User, current_user.id)

        if token.status != "LISTED":
            flash("Token no longer for sale", "danger")
            return redirect(url_for("tokens.market"))
        if seller.id == buyer.id:
            flash("You cannot buy your own token", "warning")
            return redirect(url_for("tokens.market"))
        if not is_sale_window_open(token):
            listing.status = "EXPIRED"
            token.status = "EXPIRED"
            db.session.flush()
            flash("Sale window closed for this token", "warning")
            return redirect(url_for("tokens.market"))

        # Enforce daily cap for buyer (max MEAL_TOKEN_LIMIT per date+slot)
        limit = int(current_app.config.get("MEAL_TOKEN_LIMIT", 4))
        existing_count = (
            db.session.query(func.count())
            .select_from(Token)
            .filter(
                Token.user_id == buyer.id,
                Token.meal_date == token.meal_date,
                Token.time_slot == token.time_slot,
                Token.status.in_(("ACTIVE", "LISTED", "USED")),
            )
            .scalar() or 0
        )
        if existing_count >= limit:
            flash(
                f"Limit reached: you can buy at most {limit} {token.time_slot.lower()} token(s) "
                f"for {token.meal_date}.",
                "warning",
            )
            return redirect(url_for("tokens.market"))

        price = Decimal(listing.price)
        if Decimal(buyer.wallet_balance) < price:
            flash("Insufficient wallet balance", "danger")
            return redirect(url_for("tokens.wallet_view"))

        # Debit buyer, credit seller
        buyer.wallet_balance = Decimal(buyer.wallet_balance) - price
        seller.wallet_balance = Decimal(seller.wallet_balance) + price
        db.session.add(
            WalletTransaction(
                user_id=buyer.id,
                amount=-price,
                type="PURCHASE",
                ref=f"listing:{listing.id}",
                description=f"Buy token {token.code}",
            )
        )
        db.session.add(
            WalletTransaction(
                user_id=seller.id,
                amount=price,
                type="SALE",
                ref=f"listing:{listing.id}",
                description=f"Sell token {token.code}",
            )
        )

        # Transfer token
        token.user_id = buyer.id
        token.status = "ACTIVE"
        listing.status = "SOLD"
        db.session.add(
            TokenTransfer(
                token_id=token.id,
                seller_id=seller.id,
                buyer_id=buyer.id,
                price=price,
            )
        )

    flash("Token purchased and transferred", "success")
    return redirect(url_for("tokens.my_tokens"))


@bp.route("/verify", methods=["GET", "POST"])
@login_required
@roles_required("SUPERVISOR")
def manual_verify():
    if request.method == "POST":
        code = (request.form.get("code") or "").strip().upper()
        if not code:
            flash("Please enter a token code.", "warning")
            return redirect(url_for("tokens.manual_verify"))
        return redirect(url_for("tokens.verify_code", code=code))
    return render_template("tokens/manual_verify.html")


@bp.route("/verify/<code>")
@login_required
@roles_required("SUPERVISOR")
def verify_code(code):
    expire_due_tokens(db)
    code = (code or "").strip().upper()
    token = db.session.query(Token).filter_by(code=code).first()
    if not token:
        flash("Token not found.", "danger")
        return redirect(url_for("tokens.manual_verify"))

    if token.status in ("ACTIVE", "LISTED") and is_token_expired(token):
        token.status = "EXPIRED"
        if token.listing and token.listing.status == "LISTED":
            token.listing.status = "EXPIRED"
        db.session.commit()

    return render_template("tokens/verify.html", token=token)


@bp.route("/use/<int:token_id>", methods=["POST"])
@login_required
@roles_required("SUPERVISOR")
def use(token_id):
    expire_due_tokens(db)
    token = db.session.get(Token, token_id)
    if not token:
        flash("Token not found.", "danger")
        return redirect(url_for("tokens.manual_verify"))

    if token.status != "ACTIVE":
        flash(f"Token is {token.status}, cannot mark as used.", "warning")
        return redirect(url_for("tokens.verify_code", code=token.code))

    token.status = "USED"
    db.session.commit()
    flash("Token marked as used.", "success")
    return redirect(url_for("tokens.verify_code", code=token.code))


@bp.route("/scan")
@login_required
@roles_required("SUPERVISOR")
def scan():
    return render_template("tokens/scan.html")


@bp.post("/api/verify")
@login_required
@roles_required("SUPERVISOR")
def api_verify():
    expire_due_tokens(db)  # opportunistic expire
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip().upper()
    if not code:
        return jsonify(ok=False, status="INVALID_REQUEST", message="Missing code"), 400

    token = db.session.query(Token).filter_by(code=code).first()
    if not token:
        return jsonify(ok=False, status="NOT_FOUND", message="Token not found"), 404

    # If it should be expired now, mark it
    if token.status in ("ACTIVE", "LISTED") and is_token_expired(token):
        token.status = "EXPIRED"
        if token.listing and token.listing.status == "LISTED":
            token.listing.status = "EXPIRED"
        db.session.commit()

    return jsonify(
        ok=True,
        status=str(token.status),
        token=dict(
            id=token.id,
            code=token.code,
            meal_date=str(token.meal_date),
            time_slot=token.time_slot,
            preference=token.preference,
            user_email=token.user.email,
            user_name=token.user.name,          # NEW
            user_code=getattr(token.user, "user_code", "")  # NEW
        ),
    )

@bp.post("/api/use")
@login_required
@roles_required("SUPERVISOR")
def api_use():
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip().upper()
    if not code:
        return jsonify(ok=False, status="INVALID_REQUEST"), 400

    expire_due_tokens(db)
    token = db.session.query(Token).filter_by(code=code).first()
    if not token:
        return jsonify(ok=False, status="NOT_FOUND"), 404
    if token.status == "USED":
        return jsonify(ok=False, status="ALREADY_USED"), 409
    if token.status != "ACTIVE":
        return jsonify(ok=False, status=str(token.status)), 409

    token.status = "USED"
    db.session.commit()
    return jsonify(ok=True, status="USED")