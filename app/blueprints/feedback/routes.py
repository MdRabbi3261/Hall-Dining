# app/blueprints/feedback/routes.py
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from sqlalchemy import and_, func
from datetime import date as d
from ...extensions import db
from ...models import Feedback, Token, User
from ...utils.decorators import roles_required

bp = Blueprint("feedback", __name__, url_prefix="/feedback")

def _eligible_tokens_for_user(uid: int):
    """
    Tokens that are USED and do not already have feedback submitted by this user
    for that same date+slot.
    """
    subq = (
        db.session.query(Feedback.meal_date, Feedback.time_slot)
        .filter(Feedback.user_id == uid)
        .subquery()
    )
    return (
        db.session.query(Token)
        .filter(Token.user_id == uid, Token.status == "USED")
        .outerjoin(
            subq,
            and_(Token.meal_date == subq.c.meal_date, Token.time_slot == subq.c.time_slot),
        )
        .filter(subq.c.meal_date.is_(None))  # no feedback yet for that date+slot
        .order_by(Token.meal_date.desc())
        .all()
    )

@bp.route("", methods=["GET"])
@login_required
def eligible():
    tokens = _eligible_tokens_for_user(current_user.id)
    my_feedback = (
        db.session.query(Feedback)
        .filter_by(user_id=current_user.id)
        .order_by(Feedback.created_at.desc())
        .limit(10)
        .all()
    )
    return render_template("feedback/eligible.html", tokens=tokens, my_feedback=my_feedback)

@bp.route("", methods=["POST"])
@login_required
def submit():
    token_id = request.form.get("token_id")
    rating = request.form.get("rating")
    comments = (request.form.get("comments") or "").strip()

    # Validate inputs
    try:
        token_id = int(token_id)
        rating = int(rating)
    except Exception:
        flash("Invalid submission.", "danger")
        return redirect(url_for("feedback.eligible"))

    if rating < 0 or rating > 10:
        flash("Rating must be between 0 and 10.", "warning")
        return redirect(url_for("feedback.eligible"))

    token = db.session.get(Token, token_id)
    if not token or token.user_id != current_user.id:
        flash("Invalid token.", "danger")
        return redirect(url_for("feedback.eligible"))
    if token.status != "USED":
        flash("You can only give feedback after using the meal.", "warning")
        return redirect(url_for("feedback.eligible"))

    # Enforce one per user per date+slot
    exists = (
        db.session.query(Feedback)
        .filter_by(user_id=current_user.id, meal_date=token.meal_date, time_slot=token.time_slot)
        .first()
    )
    if exists:
        flash("You already submitted feedback for this meal.", "info")
        return redirect(url_for("feedback.eligible"))

    fb = Feedback(
        user_id=current_user.id,
        token_id=token.id,
        meal_date=token.meal_date,
        time_slot=token.time_slot,
        rating=rating,
        comments=comments or None,
    )
    db.session.add(fb)
    db.session.commit()
    flash("Thanks for your feedback!", "success")
    return redirect(url_for("feedback.eligible"))

# Admin: view feedback by date, with per-slot averages
@bp.route("/admin")
@login_required
@roles_required("SUPERVISOR")
def admin_view():
    raw = request.args.get("date")
    try:
        target = d.fromisoformat(raw) if raw else d.today()
    except ValueError:
        target = d.today()

    rows = (
        db.session.query(Feedback, User)
        .join(User, User.id == Feedback.user_id)
        .filter(Feedback.meal_date == target)
        .order_by(Feedback.created_at.desc())
        .all()
    )

    avg_rows = (
        db.session.query(Feedback.time_slot, func.avg(Feedback.rating), func.count(Feedback.id))
        .filter(Feedback.meal_date == target)
        .group_by(Feedback.time_slot)
        .all()
    )
    avg = {slot: {"avg": float(a or 0), "count": c} for slot, a, c in avg_rows}

    return render_template("feedback/admin.html", rows=rows, selected_date=target, avg=avg)