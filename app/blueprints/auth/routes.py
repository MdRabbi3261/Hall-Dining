from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta
import secrets
from ...extensions import db
from ...models import User, PasswordReset
from ...utils.email import send_reset_email

bp = Blueprint("auth", __name__, url_prefix="/auth")

@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        pw = request.form["password"]
        role_in = (request.form.get("role") or "STUDENT").upper()

        # Public registration can only set STUDENT or TEACHER; supervisors are created by admin/seed
        allowed_roles = {"STUDENT", "TEACHER"}
        role = role_in if role_in in allowed_roles else "STUDENT"

        if db.session.query(User).filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for("auth.register"))

        import secrets
        tmp_code = f"TEMP{secrets.token_hex(6).upper()}"

        u = User(name=name, email=email, role=role, user_code=tmp_code)
        u.set_password(pw)
        try:
            db.session.add(u)
            db.session.flush()  # get u.id
            u.user_code = f"MMH{u.id:06d}"
            db.session.commit()
        except Exception:
            current_app.logger.exception("Registration failed")
            db.session.rollback()
            flash("Registration failed. Please try again.", "danger")
            return redirect(url_for("auth.register"))

        flash("Account created. Please log in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html")

# app/blueprints/auth/routes.py (only the login() shown)

@bp.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        pw = request.form["password"]
        user = db.session.query(User).filter_by(email=email).first()
        if user and user.check_password(pw):
            login_user(user)
            # Admin goes to dashboard; others to schedule
            if user.role == "SUPERVISOR":
                return redirect(url_for("admin.dashboard"))
            return redirect(url_for("menu.schedule"))
        flash("Invalid credentials", "danger")
    return render_template("auth/login.html")

@bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))

@bp.route("/forgot", methods=["GET","POST"])
def forgot():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        user = db.session.query(User).filter_by(email=email).first()
        if user:
            # Optional: invalidate any existing reset tokens for this user
            db.session.query(PasswordReset).filter_by(user_id=user.id).delete()

            token = secrets.token_hex(16)
            pr = PasswordReset(user_id=user.id, token=token, expires_at=datetime.utcnow()+timedelta(hours=1))
            db.session.add(pr); db.session.commit()

            reset_link = url_for("auth.reset", token=token, _external=True)
            try:
                send_reset_email(user.email, reset_link)
                flash("Reset link sent to your email address.", "success")
            except Exception as e:
                current_app.logger.exception("Failed to send reset email")
                # Fallback: still show the link so you’re not blocked in dev
                flash(f"Email delivery failed; use this link: {reset_link}", "warning")
        else:
            # To avoid account enumeration, show generic message
            flash("If the email exists, a reset link will be sent.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot.html")
@bp.route("/reset/<token>", methods=["GET","POST"])
def reset(token):
    pr = db.session.query(PasswordReset).filter_by(token=token).first()
    if not pr or pr.expires_at < datetime.utcnow():
        flash("Invalid or expired token", "danger")
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        pw = request.form["password"]
        user = db.session.get(User, pr.user_id)
        user.set_password(pw)
        db.session.delete(pr); db.session.commit()
        flash("Password updated", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset.html")