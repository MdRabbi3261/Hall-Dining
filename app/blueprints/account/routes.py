from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, session
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from decimal import Decimal
import os, secrets

from ...extensions import db
from ...models import User, WalletTransaction, Token

bp = Blueprint("account", __name__, url_prefix="/account")

ALLOWED_AVATAR_EXT = {"png", "jpg", "jpeg", "gif"}

def _rel_from_app(abs_path: str) -> str:
    # Store relative like "static/uploads/avatars/..."
    return abs_path.replace("app/", "", 1) if abs_path.startswith("app/") else abs_path

@bp.route("/profile", methods=["GET"])
@login_required
def profile():
    # recent activity
    txns = (
        db.session.query(WalletTransaction)
        .filter_by(user_id=current_user.id)
        .order_by(WalletTransaction.created_at.desc())
        .limit(5)
        .all()
    )
    tokens = (
        db.session.query(Token)
        .filter_by(user_id=current_user.id)
        .order_by(Token.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template("account/profile.html", txns=txns, tokens=tokens)

@bp.route("/profile", methods=["POST"])
@login_required
def profile_update():
    name = (request.form.get("name") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    hall = (request.form.get("hall") or "").strip()
    locale = (request.form.get("locale") or "").strip() or "en"

    if not name:
        flash("Name is required.", "danger")
        return redirect(url_for("account.profile"))

    current_user.name = name
    current_user.phone = phone or None
    current_user.hall = hall or None
    current_user.locale = locale
    # Update session language immediately
    session["lang"] = locale

    db.session.commit()
    flash("Profile updated.", "success")
    return redirect(url_for("account.profile"))

@bp.route("/profile/password", methods=["POST"])
@login_required
def profile_password():
    from werkzeug.security import check_password_hash

    current_pw = request.form.get("current_password") or ""
    new_pw = request.form.get("new_password") or ""
    confirm_pw = request.form.get("confirm_password") or ""

    if not current_user.check_password(current_pw):
        flash("Current password is incorrect.", "danger")
        return redirect(url_for("account.profile"))
    if len(new_pw) < 6:
        flash("New password must be at least 6 characters.", "warning")
        return redirect(url_for("account.profile"))
    if new_pw != confirm_pw:
        flash("New password and confirm do not match.", "warning")
        return redirect(url_for("account.profile"))

    current_user.set_password(new_pw)
    db.session.commit()
    flash("Password changed successfully.", "success")
    return redirect(url_for("account.profile"))

@bp.route("/profile/avatar", methods=["POST"])
@login_required
def profile_avatar():
    file = request.files.get("avatar")
    if not file or not file.filename:
        flash("Please choose an image file.", "warning")
        return redirect(url_for("account.profile"))

    # Validate extension
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_AVATAR_EXT:
        flash("Only PNG, JPG, JPEG, GIF allowed.", "danger")
        return redirect(url_for("account.profile"))

    # Validate size
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    max_bytes = current_app.config.get("AVATAR_MAX_BYTES", 2 * 1024 * 1024)
    if size > max_bytes:
        flash("Image too large (max 2MB).", "danger")
        return redirect(url_for("account.profile"))

    # Save
    folder = current_app.config.get("AVATAR_FOLDER", "app/static/uploads/avatars")
    os.makedirs(folder, exist_ok=True)
    fname = f"user{current_user.id}_{secrets.token_hex(4)}.{ext}"
    abs_path = os.path.join(folder, secure_filename(fname))
    file.save(abs_path)

    # Optionally remove old avatar file
    try:
        if current_user.avatar_path:
            old_abs = os.path.join(current_app.root_path, current_user.avatar_path.lstrip("/"))
            if os.path.isfile(old_abs):
                os.remove(old_abs)
    except Exception:
        pass

    current_user.avatar_path = _rel_from_app(abs_path)
    db.session.commit()
    flash("Avatar updated.", "success")
    return redirect(url_for("account.profile"))