# app/utils/timeutils.py
from datetime import datetime, date, time as dtime, timezone, timedelta
from flask import current_app
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def _parse_hhmm(s: str) -> dtime:
    h, m = map(int, s.split(":"))
    return dtime(hour=h, minute=m)

def _get_tz():
    """
    Resolve the app-configured time zone.
    - Preferred: IANA TZ via zoneinfo + tzdata (e.g., Asia/Dhaka).
    - Fallbacks:
        * For Asia/Dhaka -> fixed UTC+06:00
        * For "+HH:MM"/"-HH:MM" strings -> fixed offset
        * Otherwise -> UTC
    """
    tz_name = (current_app.config.get("TIMEZONE") or "Asia/Dhaka").strip()

    # Try real IANA zone first
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        pass
    except Exception:
        pass

    # Friendly fallback for Bangladesh
    if tz_name in ("Asia/Dhaka", "BD", "BST", "BDT"):
        return timezone(timedelta(hours=6))

    # Support simple fixed-offset strings like "+06:00" or "-05"
    if tz_name and (tz_name[0] in "+-"):
        try:
            sign = 1 if tz_name[0] == "+" else -1
            body = tz_name[1:]
            if ":" in body:
                h, m = map(int, body.split(":", 1))
            else:
                h, m = int(body), 0
            return timezone(sign * timedelta(hours=h, minutes=m))
        except Exception:
            pass

    # Ultimate fallback
    return timezone.utc

def now_tz() -> datetime:
    return datetime.now(_get_tz())

def meal_cutoff_dt(meal_date: date, time_slot: str) -> datetime:
    tz = _get_tz()
    cutoff_str = current_app.config.get("LUNCH_CUTOFF", "11:30") if time_slot == "LUNCH" else current_app.config.get("DINNER_CUTOFF", "18:30")
    cutoff_t = _parse_hhmm(cutoff_str)
    return datetime.combine(meal_date, cutoff_t, tzinfo=tz)

def is_sale_window_open(token) -> bool:
    return now_tz() < meal_cutoff_dt(token.meal_date, token.time_slot)

def is_token_expired(token) -> bool:
    if token.status == "USED":
        return False
    return now_tz() >= meal_cutoff_dt(token.meal_date, token.time_slot)

def expire_due_tokens(db):
    """
    Mark tokens as EXPIRED if meal time has passed.
    Also expire active listings tied to those tokens.
    Safe to call often.
    """
    from ..models import Token, TokenListing

    current = now_tz()
    today = current.date()

    lunch_cutoff = _parse_hhmm(current_app.config.get("LUNCH_CUTOFF", "11:30"))
    dinner_cutoff = _parse_hhmm(current_app.config.get("DINNER_CUTOFF", "18:30"))
    now_time = current.timetz().replace(tzinfo=None)  # compare as local time-of-day

    # 1) Anything before today => expired
    q1 = db.session.query(Token).filter(
        Token.status.in_(("ACTIVE", "LISTED")),
        Token.meal_date < today
    )
    for t in q1.all():
        t.status = "EXPIRED"
        if t.listing and t.listing.status == "LISTED":
            t.listing.status = "EXPIRED"

    # 2) Today's Lunch passed
    if now_time >= lunch_cutoff:
        q2 = db.session.query(Token).filter(
            Token.status.in_(("ACTIVE", "LISTED")),
            Token.meal_date == today,
            Token.time_slot == "LUNCH"
        )
        for t in q2.all():
            t.status = "EXPIRED"
            if t.listing and t.listing.status == "LISTED":
                t.listing.status = "EXPIRED"

    # 3) Today's Dinner passed
    if now_time >= dinner_cutoff:
        q3 = db.session.query(Token).filter(
            Token.status.in_(("ACTIVE", "LISTED")),
            Token.meal_date == today,
            Token.time_slot == "DINNER"
        )
        for t in q3.all():
            t.status = "EXPIRED"
            if t.listing and t.listing.status == "LISTED":
                t.listing.status = "EXPIRED"

    db.session.commit()