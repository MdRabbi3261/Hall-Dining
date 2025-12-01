from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from flask import Blueprint, render_template, request, redirect, url_for, session, flash, current_app
from flask_login import login_required, current_user

from ...extensions import db
from ...models import (
    FoodItem, Order, OrderItem, Payment, User, WalletTransaction,
    Token, Category,
)
from ...utils.mealplan import get_plan_for, choices_list
from ...utils.token_issue import finalize_paid_order
from ...utils.decorators import roles_required


bp = Blueprint("orders", __name__, url_prefix="/orders")


def ensure_meal_token_item(slot: str, price: Decimal) -> int:
    cat = db.session.query(Category).filter_by(name_en="Meal Tokens").first()
    if not cat:
        cat = Category(name_en="Meal Tokens", name_bn="মিল টোকেন", sort_order=999)
        db.session.add(cat)
        db.session.flush()

    name_en = f"Meal Token ({slot.title()})"
    name_bn = "মিল টোকেন (লাঞ্চ)" if slot.upper() == "LUNCH" else "মিল টোকেন (ডিনার)"
    item = db.session.query(FoodItem).filter_by(category_id=cat.id, name_en=name_en).first()
    if not item:
        item = FoodItem(category_id=cat.id, name_en=name_en, name_bn=name_bn, price=price, is_available=True)
        db.session.add(item)
        db.session.flush()
    else:
        item.price = price
        db.session.flush()
    return item.id


def get_cart():
    return session.setdefault("cart", [])


@bp.route("/cart")
@login_required
def cart():
    cart = get_cart()
    items, total = [], Decimal("0.00")
    for row in cart:
        fi = db.session.get(FoodItem, row["id"])
        if not fi:
            continue
        price = Decimal(str(fi.price))
        line_total = price * Decimal(row["qty"])
        total += line_total
        items.append({"food": fi, "qty": row["qty"], "pref": row.get("pref"), "line_total": line_total})
    return render_template("orders/cart.html", items=items, total=total)


@bp.route("/cart/add", methods=["POST"])
@login_required
def cart_add():
    food_id = int(request.form["food_id"])
    qty = int(request.form.get("qty", 1))
    pref = request.form.get("pref")
    cart = get_cart()
    for row in cart:
        if row["id"] == food_id:
            row["qty"] += qty
            session.modified = True
            break
    else:
        cart.append({"id": food_id, "qty": qty, "pref": pref})
        session.modified = True
    flash("Added to cart", "success")
    return redirect(url_for("menu.menu"))


@bp.route("/cart/remove/<int:food_id>")
@login_required
def cart_remove(food_id):
    cart = get_cart()
    session["cart"] = [row for row in cart if row["id"] != food_id]
    session.modified = True
    return redirect(url_for("orders.cart"))


@bp.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    if request.method == "POST":
        try:
            time_slot = request.form["time_slot"]  # LUNCH/DINNER
            meal_date = date.fromisoformat(request.form["meal_date"])
        except Exception:
            flash("Invalid meal date or time slot", "danger")
            return redirect(url_for("orders.checkout"))

        cart = get_cart()
        if not cart:
            flash("Cart is empty", "warning")
            return redirect(url_for("menu.menu"))

        # Per-user daily cap (one token issued per order via finalize)
        limit = int(current_app.config.get("MEAL_TOKEN_LIMIT", 4))
        existing_count = (
            db.session.query(func.count())
            .select_from(Token)
            .filter(
                Token.user_id == current_user.id,
                Token.meal_date == meal_date,
                Token.time_slot == time_slot,
                Token.status.in_(("ACTIVE", "LISTED", "USED")),
            )
            .scalar() or 0
        )
        if existing_count >= limit:
            flash(f"Limit reached: you can buy at most {limit} {time_slot.lower()} token(s) for {meal_date}.", "warning")
            return redirect(url_for("orders.checkout"))

        # Load items and calculate total
        food_ids = [row["id"] for row in cart]
        foods = db.session.query(FoodItem).filter(
            FoodItem.id.in_(food_ids),
            FoodItem.is_available == True
        ).all()
        if len(foods) != len(cart):
            flash("Some items are unavailable", "danger")
            return redirect(url_for("orders.cart"))

        total = Decimal("0.00")
        price_map = {f.id: Decimal(str(f.price)) for f in foods}
        for row in cart:
            total += price_map[row["id"]] * Decimal(row["qty"])

        # Wallet check
        u = db.session.get(User, current_user.id)
        if Decimal(u.wallet_balance) < total:
            flash("Insufficient wallet balance. Please top up.", "danger")
            return redirect(url_for("tokens.wallet_view"))

        # Create order, items, payment, debit wallet
        try:
            order = Order(
                user_id=u.id,
                total=total,
                payment_method="WALLET",
                meal_date=meal_date,
                time_slot=time_slot,
                status="PENDING",
                payment_status="PENDING",
            )
            db.session.add(order)
            db.session.flush()  # get order.id

            for row in cart:
                db.session.add(OrderItem(
                    order_id=order.id,
                    food_item_id=row["id"],
                    quantity=row["qty"],
                    unit_price=price_map[row["id"]],
                    preferences=row.get("pref"),
                ))

            pay = Payment(
                order_id=order.id,
                provider="WALLET",
                amount=total,
                status="SUCCEEDED",
                currency="BDT",
            )
            db.session.add(pay)

            # Debit wallet and write ledger
            u.wallet_balance = Decimal(u.wallet_balance) - total
            db.session.add(WalletTransaction(
                user_id=u.id,
                amount=-total,
                type="PURCHASE",
                ref=f"order:{order.id}",
                description=f"Wallet payment for order {order.id} ({time_slot} {meal_date})",
            ))

            # Mark order paid
            order.payment_status = "SUCCEEDED"
            order.status = "PAID"

            db.session.commit()
        except Exception:
            current_app.logger.exception("Checkout failed, rolling back")
            db.session.rollback()
            flash("Checkout failed. Please try again.", "danger")
            return redirect(url_for("orders.cart"))

        # Issue token (commits inside and sends email)
        finalize_paid_order(order)

        session.pop("cart", None)
        flash("Paid from wallet. Token issued.", "success")
        return redirect(url_for("orders.my_orders"))

    return render_template("orders/checkout.html")


@bp.route("")
@login_required
def my_orders():
    orders = db.session.query(Order).filter_by(user_id=current_user.id).order_by(Order.created_at.desc()).all()
    return render_template("orders/my_orders.html", orders=orders)


@bp.route("/admin/<int:order_id>/capture", methods=["POST"])
@login_required
@roles_required("SUPERVISOR")
def capture(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        return ("Not found", 404)
    order.payment_status = "SUCCEEDED"
    order.status = "PAID"
    order.payment.status = "SUCCEEDED"
    db.session.commit()
    finalize_paid_order(order)
    flash("Payment captured and token sent.", "success")
    return redirect(url_for("admin.orders_admin"))


@bp.route("/buy", methods=["GET", "POST"])
@login_required
def buy_token():
    # Default date = tomorrow; cannot buy for today or past
    tomorrow = date.today() + timedelta(days=1)

    if request.method == "POST":
        slot = (request.form.get("slot") or "LUNCH").upper()
        try:
            meal_date = date.fromisoformat(request.form.get("meal_date"))
        except Exception:
            flash("Invalid date", "danger")
            return redirect(url_for("orders.buy_token"))

        # Enforce tomorrow or later
        if meal_date <= date.today():
            flash("You can only buy tokens for next days (not today).", "warning")
            return redirect(url_for("orders.buy_token", date=tomorrow.isoformat()))

        plan = get_plan_for(meal_date, slot)
        if not plan:
            flash("No meal plan for that day/slot", "warning")
            return redirect(url_for("orders.buy_token", date=tomorrow.isoformat()))

        choices = choices_list(plan)
        preference = (request.form.get("preference") or "").upper() if choices else None
        if choices and preference not in choices:
            flash("Please select a valid preference", "danger")
            return redirect(url_for("orders.buy_token", date=meal_date.isoformat()))

        # Daily cap: at most N tokens per user per date+slot
        limit = int(current_app.config.get("MEAL_TOKEN_LIMIT", 4))
        u = db.session.get(User, current_user.id)
        existing_count = (
            db.session.query(func.count())
            .select_from(Token)
            .filter(
                Token.user_id == u.id,
                Token.meal_date == meal_date,
                Token.time_slot == slot,
                Token.status.in_(("ACTIVE", "LISTED", "USED")),
            )
            .scalar() or 0
        )
        if existing_count >= limit:
            flash(f"Limit reached: you can buy at most {limit} {slot.lower()} token(s) for {meal_date}.", "warning")
            return redirect(url_for("orders.buy_token", date=meal_date.isoformat()))

        price = Decimal(str(plan.price))
        if Decimal(u.wallet_balance) < price:
            flash("Insufficient wallet balance. Please top up.", "danger")
            return redirect(url_for("tokens.wallet_view"))

        try:
            # Create order
            order = Order(
                user_id=u.id, total=price, payment_method="WALLET",
                meal_date=meal_date, time_slot=slot,
                status="PENDING", payment_status="PENDING",
            )
            db.session.add(order)
            db.session.flush()

            # Ensure a FoodItem exists for this slot to satisfy NOT NULL FK
            item_id = ensure_meal_token_item(slot, price)

            db.session.add(OrderItem(
                order_id=order.id, food_item_id=item_id, quantity=1,
                unit_price=price, preferences=(preference or None)
            ))

            # Wallet payment
            db.session.add(Payment(order_id=order.id, provider="WALLET", amount=price, status="SUCCEEDED", currency="BDT"))
            u.wallet_balance = Decimal(u.wallet_balance) - price
            db.session.add(WalletTransaction(
                user_id=u.id, amount=-price, type="PURCHASE",
                ref=f"order:{order.id}", description=f"{slot} {meal_date} token"
            ))
            order.payment_status = "SUCCEEDED"
            order.status = "PAID"
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Could not place order due to a constraint. Please try again.", "danger")
            return redirect(url_for("orders.buy_token", date=meal_date.isoformat()))
        except Exception:
            current_app.logger.exception("Buy token failed")
            db.session.rollback()
            flash("Failed to place order. Try again.", "danger")
            return redirect(url_for("orders.buy_token", date=meal_date.isoformat()))

        finalize_paid_order(order, preference=preference)
        flash("Token purchased from wallet.", "success")
        return redirect(url_for("tokens.my_tokens"))

    # GET: one page with both slots for selected date (default = tomorrow)
    try:
        selected = date.fromisoformat(request.args.get("date")) if request.args.get("date") else tomorrow
    except Exception:
        selected = tomorrow

    # If today/past is forced via URL, bump to tomorrow
    if selected <= date.today():
        return redirect(url_for("orders.buy_token", date=tomorrow.isoformat()))

    lunch_plan = get_plan_for(selected, "LUNCH")
    dinner_plan = get_plan_for(selected, "DINNER")
    lunch_choices = choices_list(lunch_plan) if lunch_plan else []
    dinner_choices = choices_list(dinner_plan) if dinner_plan else []

    # Counts to show and to disable buttons if limit reached
    limit = int(current_app.config.get("MEAL_TOKEN_LIMIT", 4))
    lunch_count = (
        db.session.query(func.count())
        .select_from(Token)
        .filter(
            Token.user_id == current_user.id,
            Token.meal_date == selected,
            Token.time_slot == "LUNCH",
            Token.status.in_(("ACTIVE", "LISTED", "USED")),
        ).scalar() or 0
    )
    dinner_count = (
        db.session.query(func.count())
        .select_from(Token)
        .filter(
            Token.user_id == current_user.id,
            Token.meal_date == selected,
            Token.time_slot == "DINNER",
            Token.status.in_(("ACTIVE", "LISTED", "USED")),
        ).scalar() or 0
    )

    return render_template(
        "orders/buy.html",
        meal_date=selected,
        tomorrow=tomorrow,
        lunch_plan=lunch_plan,
        dinner_plan=dinner_plan,
        lunch_choices=lunch_choices,
        dinner_choices=dinner_choices,
        lunch_count=lunch_count,
        dinner_count=dinner_count,
        limit=limit,
    )