from datetime import date, timedelta
from sqlalchemy import func, select
from ...models import Token, TokenTransfer
from ...utils.timeutils import expire_due_tokens
from decimal import Decimal
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required
from sqlalchemy import func
from sqlalchemy import or_
from ...utils.decorators import roles_required
from ...extensions import db
from sqlalchemy import or_, cast, String
from ...models import (
    User, Order, Payment, Token, TokenListing, TokenTransfer,
    Feedback, WalletTransaction
)
from ...utils.mealplan import get_plan_for
from ...utils.timeutils import expire_due_tokens
from sqlalchemy import func, select
from ...models import MealPlan
from ...models import (
    User, Order, Payment, Token, TokenListing, Feedback,
    Category, FoodItem, WalletTransaction, TokenTransfer  # add TokenTransfer
)

bp = Blueprint("admin", __name__, url_prefix="/admin")

@bp.route("/dashboard")
@login_required
@roles_required("SUPERVISOR")
def dashboard():
    expire_due_tokens(db)

    today_d = date.today()
    tomorrow_d = today_d + timedelta(days=1)

    # Top-level stats used by your template
    stats = {
        "students": db.session.query(User).filter_by(role="STUDENT").count(),
        "teachers": db.session.query(User).filter_by(role="TEACHER").count(),
        "orders": db.session.query(Order).count(),
        "revenue": db.session.query(func.sum(Payment.amount))
                     .filter(Payment.status == "SUCCEEDED")
                     .scalar() or 0,
        "tokens": db.session.query(Token).count(),
    }

    # Helper for today's slot breakdown
    def slot_counts(slot: str):
        total = db.session.query(func.count(Token.id)).filter(
            Token.meal_date == today_d,
            Token.time_slot == slot,
            Token.status.in_(("ACTIVE", "LISTED", "USED")),
        ).scalar() or 0
        used = db.session.query(func.count(Token.id)).filter(
            Token.meal_date == today_d,
            Token.time_slot == slot,
            Token.status == "USED",
        ).scalar() or 0
        expired = db.session.query(func.count(Token.id)).filter(
            Token.meal_date == today_d,
            Token.time_slot == slot,
            Token.status == "EXPIRED",
        ).scalar() or 0
        listed = db.session.query(func.count(Token.id)).filter(
            Token.meal_date == today_d,
            Token.time_slot == slot,
            Token.status == "LISTED",
        ).scalar() or 0
        return dict(total=total, used=used, remaining=total - used, expired=expired, listed=listed)

    # "today" dict as your template expects
    today = {
        "date": today_d,
        "revenue_today": db.session.query(func.sum(Payment.amount)).filter(
            Payment.status == "SUCCEEDED",
            func.date(Payment.created_at) == today_d
        ).scalar() or 0,
        "lunch": slot_counts("LUNCH"),
        "dinner": slot_counts("DINNER"),
    }

    # Marketplace summary
    market = {
        "listed_now": db.session.query(func.count(TokenListing.id))
                       .join(Token, TokenListing.token)
                       .filter(TokenListing.status == "LISTED", Token.status == "LISTED")
                       .scalar() or 0
    }
    sold_cnt, sold_amt = db.session.query(
        func.count(TokenTransfer.id), func.sum(TokenTransfer.price)
    ).join(Token, Token.id == TokenTransfer.token_id).filter(
        Token.meal_date == today_d
    ).one()
    market["sold_today"] = int(sold_cnt or 0)
    market["sold_amount_today"] = float(sold_amt or 0)

    # Feedback averages for today
    fb_rows = db.session.query(
        Feedback.time_slot, func.avg(Feedback.rating), func.count(Feedback.id)
    ).filter(Feedback.meal_date == today_d).group_by(Feedback.time_slot).all()
    feedback = {
        "lunch_avg": 0.0, "lunch_count": 0,
        "dinner_avg": 0.0, "dinner_count": 0
    }
    for slot, avg, cnt in fb_rows:
        if slot == "LUNCH":
            feedback["lunch_avg"] = float(avg or 0)
            feedback["lunch_count"] = int(cnt or 0)
        elif slot == "DINNER":
            feedback["dinner_avg"] = float(avg or 0)
            feedback["dinner_count"] = int(cnt or 0)

    # Wallet totals and top-ups today
    wallet = {
        "total_balance": db.session.query(func.sum(User.wallet_balance)).scalar() or 0,
        "topups_today": db.session.query(func.count(WalletTransaction.id)).filter(
            WalletTransaction.type == "TOPUP",
            func.date(WalletTransaction.created_at) == today_d
        ).scalar() or 0
    }

    # Tomorrow’s meal plan
    next_plan = {
        "date": tomorrow_d,
        "lunch": get_plan_for(tomorrow_d, "LUNCH"),
        "dinner": get_plan_for(tomorrow_d, "DINNER"),
    }

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        today=today,
        market=market,
        feedback=feedback,
        wallet=wallet,
        next_plan=next_plan,
    )

@bp.route("/orders")
@login_required
@roles_required("SUPERVISOR")
def orders_admin():
    orders = db.session.query(Order).order_by(Order.created_at.desc()).all()
    return render_template("admin/orders.html", orders=orders)

@bp.route("/orders/<int:order_id>/status", methods=["POST"])
@login_required
@roles_required("SUPERVISOR")
def order_status(order_id):
    new_status = request.form["status"]
    order = db.session.get(Order, order_id)
    order.status = new_status
    db.session.commit()
    return redirect(url_for("admin.orders_admin"))

@bp.route("/menu")
@login_required
@roles_required("SUPERVISOR")
def menu_admin():
    cats = db.session.query(Category).order_by(Category.sort_order).all()
    items = db.session.query(FoodItem).all()
    return render_template("admin/menu_admin.html", categories=cats, items=items)

@bp.route("/tokens")
@login_required
@roles_required("SUPERVISOR")
def tokens_admin():
    expire_due_tokens(db)
    tokens = db.session.query(Token).order_by(Token.created_at.desc()).all()
    listings = db.session.query(TokenListing).order_by(TokenListing.created_at.desc()).all()
    return render_template("admin/tokens.html", tokens=tokens, listings=listings)

@bp.route("/reports")
@login_required
@roles_required("SUPERVISOR")
def reports():
    top_items = db.session.execute(
        db.text("""
        SELECT fi.name_en, SUM(oi.quantity) qty
        FROM order_item oi
        JOIN food_item fi ON fi.id=oi.food_item_id
        GROUP BY fi.name_en ORDER BY qty DESC LIMIT 10
        """)
    ).all()
    payments = db.session.execute(
        db.text("SELECT status, COUNT(*) cnt, SUM(amount) amt FROM payment GROUP BY status")
    ).all()
    return render_template("admin/reports.html", top_items=top_items, payments=payments)

@bp.route("/meals-summary")
@login_required
@roles_required("SUPERVISOR")
def meals_summary():
    expire_due_tokens(db)
    raw = request.args.get("date")
    try:
        target = date.fromisoformat(raw) if raw else date.today()
    except ValueError:
        target = date.today()

    def count_status(slot, statuses):
        stmt = (
            select(func.count(Token.id))
            .where(
                Token.meal_date == target,
                Token.time_slot == slot,
                Token.status.in_(tuple(statuses)),
            )
        )
        return db.session.execute(stmt).scalar() or 0

    def pref_breakdown(slot):
        # Count only valid tokens (ACTIVE/LISTED/USED)
        pref_expr = func.upper(Token.preference)
        stmt = (
            select(pref_expr.label("pref"), func.count(Token.id))
            .where(
                Token.meal_date == target,
                Token.time_slot == slot,
                Token.status.in_(("ACTIVE", "LISTED", "USED")),
            )
            .group_by(pref_expr)
        )
        rows = db.session.execute(stmt).all()
        counts = {"CHICKEN": 0, "FISH": 0, "EGG": 0, "NONE": 0}
        for pref, cnt in rows:
            key = (pref or "NONE")
            counts[key] = counts.get(key, 0) + int(cnt or 0)
        return counts

    data = {}
    for slot in ("LUNCH", "DINNER"):
        total_valid = count_status(slot, ("ACTIVE", "LISTED", "USED"))
        used = count_status(slot, ("USED",))
        expired = count_status(slot, ("EXPIRED",))
        remaining = total_valid - used

        transfers_stmt = (
            select(func.count())
            .select_from(TokenTransfer)
            .join(Token, Token.id == TokenTransfer.token_id)
            .where(Token.meal_date == target, Token.time_slot == slot)
        )
        transfers = db.session.execute(transfers_stmt).scalar() or 0

        pref = pref_breakdown(slot)

        data[slot] = dict(
            total=total_valid,
            used=used,
            remaining=remaining,
            expired=expired,
            transfers=transfers,
            chicken=pref.get("CHICKEN", 0),
            fish=pref.get("FISH", 0),
            egg=pref.get("EGG", 0),
            none=pref.get("NONE", 0),   # plans with no choice (e.g., Khichuri)
        )

    return render_template("admin/meals_summary.html", selected_date=target, data=data)
# New: wallet admin (top-up)
@bp.route("/wallets", methods=["GET", "POST"])
@login_required
@roles_required("SUPERVISOR")
def wallets_admin():
    from decimal import Decimal
    from sqlalchemy import or_

    if request.method == "POST":
        user_id = int(request.form["user_id"])
        q = (request.form.get("q") or "").strip()  # preserve current search
        try:
            amount = Decimal(request.form["amount"])
        except Exception:
            flash("Invalid amount", "danger")
            return redirect(url_for("admin.wallets_admin", q=q))

        if amount == 0:
            flash("Amount cannot be zero.", "warning")
            return redirect(url_for("admin.wallets_admin", q=q))

        u = db.session.get(User, user_id)
        if not u:
            flash("User not found", "danger")
            return redirect(url_for("admin.wallets_admin", q=q))

        u.wallet_balance = (u.wallet_balance or 0) + amount
        db.session.add(WalletTransaction(
            user_id=u.id, amount=amount, type="TOPUP",
            description="Admin top-up"
        ))
        db.session.commit()
        flash("Wallet updated", "success")
        return redirect(url_for("admin.wallets_admin", q=q))

    # GET: search
    q = (request.args.get("q") or "").strip()
    users_q = db.session.query(User)
    if q:
        like = f"%{q}%"
        # Try numeric id match too
        id_filters = []
        if q.isdigit():
            id_filters.append(User.id == int(q))
        users_q = users_q.filter(
            or_(
                User.user_code.ilike(like),
                User.name.ilike(like),
                User.email.ilike(like),
                User.phone.ilike(like),
                User.hall.ilike(like),
                *id_filters
            )
        )
    users = users_q.order_by(User.name.asc()).all()
    return render_template("admin/wallets.html", users=users, q=q)

@bp.route("/meal-plan", methods=["GET","POST"])
@login_required
@roles_required("SUPERVISOR")
def meal_plan_admin():
    if request.method == "POST":
        pid = int(request.form["id"])
        p = db.session.get(MealPlan, pid)
        p.items_text = request.form["items_text"]
        p.choices_text = request.form.get("choices_text") or None
        p.price = request.form["price"]
        p.note = request.form.get("note") or None
        db.session.commit()
        flash("Updated", "success")
        return redirect(url_for("admin.meal_plan_admin"))

    plans = db.session.query(MealPlan).order_by(MealPlan.day_of_week, MealPlan.time_slot).all()
    return render_template("admin/meal_plan.html", plans=plans)

from ...utils.timeutils import expire_due_tokens

@bp.route("/expire-now", methods=["POST"])
@login_required
@roles_required("SUPERVISOR")
def expire_now():
    expire_due_tokens(db)
    flash("Expired due tokens.", "success")
    return redirect(url_for("admin.tokens_admin"))