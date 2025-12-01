# app/utils/email.py
import os
from flask_mail import Message
from flask import render_template, current_app
from ..extensions import mail

def _abs_path(rel_or_abs: str) -> str:
    # supports values like "static/qr/abc.png" or "/static/qr/abc.png"
    p = rel_or_abs.lstrip("/")
    return os.path.join(current_app.root_path, p)

def send_token_email(to_email: str, token_code: str, qr_rel_path: str, meal_date=None, time_slot=None):
    """
    Sends the meal token email via SMTP with the QR embedded as inline image.
    """
    msg = Message(
        subject="Your Meal Token",
        recipients=[to_email],
        sender=current_app.config.get("MAIL_DEFAULT_SENDER"),
    )

    # Prepare inline QR attachment via CID
    qr_cid = "qrimg"
    try:
        qr_abs = _abs_path(qr_rel_path)
        with open(qr_abs, "rb") as f:
            img_bytes = f.read()
        # Attach image inline and reference as cid:qrimg in HTML
        msg.attach(
            filename="token-qr.png",
            content_type="image/png",
            data=img_bytes,
            disposition="inline",
            headers=[("Content-ID", f"<{qr_cid}>")],
        )
        # Render HTML that references the CID
        msg.html = render_template(
            "emails/token_email.html",
            code=token_code,
            meal_date=meal_date,
            time_slot=time_slot,
            qr_cid=qr_cid,
            qr_path=None,  # not used when CID is present
        )
    except Exception as e:
        # Fallback: no attachment, just include a link to the image served by your app
        current_app.logger.warning(f"Could not attach QR inline, falling back to URL. Error: {e}")
        # qr_rel_path already points to something like "static/qr/xyz.png"
        public_path = "/" + qr_rel_path.lstrip("/")
        msg.html = render_template(
            "emails/token_email.html",
            code=token_code,
            meal_date=meal_date,
            time_slot=time_slot,
            qr_cid=None,
            qr_path=public_path,
        )

    try:
        mail.send(msg)
        current_app.logger.info(f"Token email sent to {to_email} for {meal_date} {time_slot}, code {token_code}")
    except Exception as e:
        current_app.logger.exception(f"Email send failed: {e}")

def send_reset_email(to_email: str, reset_link: str):
    msg = Message(
        subject="Reset your password",
        recipients=[to_email],
        sender=current_app.config.get("MAIL_DEFAULT_SENDER"),
    )
    msg.html = render_template("emails/password_reset.html", reset_link=reset_link)
    mail.send(msg)