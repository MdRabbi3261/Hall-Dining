import os
from decimal import Decimal

from flask import Flask, request, session, redirect, url_for, render_template
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from flask_babel import get_locale as _get_locale
from markupsafe import Markup
import click

from .config import Config
from .extensions import db, migrate, login_manager, mail, babel, csrf
from .utils.timeutils import expire_due_tokens
from .models import MealPlan  # used in seed


def create_app():
    app = Flask(
        __name__,
        instance_relative_config=False,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(Config)

    # Ensure folders exist
    os.makedirs(app.config.get("UPLOAD_FOLDER", "app/static/uploads"), exist_ok=True)
    os.makedirs(app.config.get("QR_FOLDER", "app/static/qr"), exist_ok=True)
    os.makedirs(app.config.get("AVATAR_FOLDER", "app/static/uploads/avatars"), exist_ok=True)

    # Init extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    mail.init_app(app)
    csrf.init_app(app)

    # Locale selection (?lang=, then session, then default)
    def select_locale():
        arg = request.args.get("lang")
        if arg:
            session["lang"] = arg
            return arg
        return session.get("lang") or app.config.get("BABEL_DEFAULT_LOCALE", "en")

    try:
        babel.init_app(app, locale_selector=select_locale)  # Flask-Babel >=4
    except TypeError:
        babel.init_app(app)
        babel.localeselector(select_locale)

    login_manager.login_view = "auth.login"

    @login_manager.user_loader
    def load_user(user_id: str):
        from .models import User
        try:
            return db.session.get(User, int(user_id))
        except Exception:
            return None

    # Jinja globals
    @app.context_processor
    def inject_globals():
        def csrf_field():
            return Markup(f'<input type="hidden" name="csrf_token" value="{generate_csrf()}">')
        return dict(csrf_token=generate_csrf, csrf_field=csrf_field, get_locale=_get_locale)

    # Blueprints
    from .blueprints.auth.routes import bp as auth_bp
    from .blueprints.menu.routes import bp as menu_bp
    from .blueprints.orders.routes import bp as orders_bp
    from .blueprints.tokens.routes import bp as tokens_bp
    from .blueprints.admin.routes import bp as admin_bp
    from .blueprints.feedback.routes import bp as feedback_bp
    from .blueprints.account.routes import bp as account_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(menu_bp)
    app.register_blueprint(orders_bp)
    app.register_blueprint(tokens_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(feedback_bp)
    app.register_blueprint(account_bp)

    # Home: supervisors -> dashboard; others -> picture home page
    @app.route("/")
    def home():
        if current_user.is_authenticated and current_user.role == "SUPERVISOR":
            return redirect(url_for("admin.dashboard"))
        hero_src = url_for("static", filename="img/home-hero.jpg")  # put your image here
        return render_template("home/cover.html", hero_src=hero_src)

    # ----- CLI: assign codes (safety) -----
    @app.cli.command("assign-codes")
    def assign_codes():
        """Backfill user_code for any user missing it."""
        from .models import User
        missing = db.session.query(User).filter((User.user_code == None) | (User.user_code == "")).all()  # noqa: E711
        for u in missing:
            u.user_code = f"MMH{u.id:06d}"
        db.session.commit()
        click.echo(f"Assigned codes for {len(missing)} users.")

    # ----- CLI: seed data (users, categories/items, meal plan, wallet) -----
    @app.cli.command("seed")
    def seed():
        """
        Seed baseline data: users, categories/items, meal plan, sample wallet.
        Idempotent where possible.
        """
        from .models import User, Category, FoodItem, WalletTransaction

        click.echo("Seeding data...")

        # Users
        admin = User.query.filter_by(email="admin@hdms.local").first()
        if not admin:
            admin = User(name="Supervisor", email="admin@hdms.local", role="SUPERVISOR", user_code="TEMPADMIN")
            admin.set_password("admin123")
            db.session.add(admin)
            db.session.flush()
            admin.user_code = f"MMH{admin.id:06d}"

        student = User.query.filter_by(email="student@hdms.local").first()
        if not student:
            student = User(name="Student", email="student@hdms.local", role="STUDENT", user_code="TEMPSTUD")
            student.set_password("student123")
            db.session.add(student)
            db.session.flush()
            student.user_code = f"MMH{student.id:06d}"

        # Categories
        def get_or_create_category(name_en, name_bn, sort_order):
            c = Category.query.filter_by(name_en=name_en).first()
            if not c:
                c = Category(name_en=name_en, name_bn=name_bn, sort_order=sort_order)
                db.session.add(c)
                db.session.flush()
            return c

        c1 = get_or_create_category("Rice & Curry", "ভাত ও তরকারি", 1)
        c2 = get_or_create_category("Snacks", "স্ন্যাকস", 2)

        # Items
        def ensure_item(cat, name_en, name_bn, price, is_available=True):
            it = FoodItem.query.filter_by(name_en=name_en).first()
            if not it:
                it = FoodItem(
                    category_id=cat.id,
                    name_en=name_en,
                    name_bn=name_bn,
                    price=price,
                    is_available=is_available,
                )
                db.session.add(it)

        ensure_item(c1, "Chicken Curry", "মুরগির ঝোল", 80)
        ensure_item(c1, "Dal", "ডাল", 20)
        ensure_item(c2, "Samosa", "সমোসা", 10)

        # Meal plan (week)
        def upsert_plan(dow, slot, items, choices, price, note="Rice & Lentils common"):
            p = MealPlan.query.filter_by(day_of_week=dow, time_slot=slot).first()
            if not p:
                p = MealPlan(day_of_week=dow, time_slot=slot, items_text=items, choices_text=choices, price=price, note=note)
                db.session.add(p)
            else:
                p.items_text, p.choices_text, p.price, p.note = items, choices, price, note

        L_PRICE = Decimal("60.00")
        D_PRICE = Decimal("60.00")
        FEAST_PRICE = Decimal("120.00")

        upsert_plan("SATURDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("SATURDAY","DINNER","Chicken/Egg", "CHICKEN|EGG", D_PRICE)

        upsert_plan("SUNDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("SUNDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)

        upsert_plan("MONDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("MONDAY","DINNER","Khichuri, Fried Egg", None, D_PRICE)

        upsert_plan("TUESDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("TUESDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)

        upsert_plan("WEDNESDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("WEDNESDAY","DINNER","Chicken/Egg", "CHICKEN|EGG", D_PRICE)

        upsert_plan("THURSDAY","LUNCH","Feast, Vegetables", None, FEAST_PRICE, note="Rice & Lentils common; Feast day")
        upsert_plan("THURSDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)

        upsert_plan("FRIDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
        upsert_plan("FRIDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)

        # Seed wallet for student
        student.wallet_balance = (student.wallet_balance or Decimal("0.00")) + Decimal("300.00")
        db.session.add(
            WalletTransaction(
                user_id=student.id,
                amount=Decimal("300.00"),
                type="TOPUP",
                description="Initial seed"
            )
        )

        db.session.commit()
        click.echo("Seed complete.")
        click.echo("Login as:")
        click.echo("  Supervisor: admin@hdms.local / admin123")
        click.echo("  Student   : student@hdms.local / student123")

    # ----- CLI: expire tokens -----
    @app.cli.command("expire-tokens")
    def expire_tokens_cmd():
        """Expire tokens whose meal time has passed."""
        expire_due_tokens(db)
        click.echo("Expired due tokens.")

    return app