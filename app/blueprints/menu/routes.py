from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required
from werkzeug.utils import secure_filename
import os
from ...extensions import db
from ...models import Category, FoodItem
from ...utils.decorators import roles_required
from datetime import date as d, timedelta
from ...models import MealPlan
from ...utils.mealplan import DAYS

bp = Blueprint("menu", __name__, url_prefix="/menu")

@bp.route("/")
def menu():
    cats = db.session.query(Category).order_by(Category.sort_order).all()
    items = db.session.query(FoodItem).filter_by(is_available=True).all()
    return render_template("menu/menu.html", categories=cats, items=items)

@bp.route("/item/new", methods=["GET","POST"])
@login_required
@roles_required("SUPERVISOR")
def item_new():
    cats = db.session.query(Category).order_by(Category.sort_order).all()
    if request.method == "POST":
        f = FoodItem(
            category_id=int(request.form["category_id"]),
            name_en=request.form["name_en"],
            name_bn=request.form["name_bn"],
            description_en=request.form.get("description_en"),
            description_bn=request.form.get("description_bn"),
            price=request.form["price"],
            is_available=True
        )
        file = request.files.get("image")
        if file and file.filename:
            filename = secure_filename(file.filename)
            path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
            file.save(path)
            f.image_path = path.replace("app/", "", 1)
        db.session.add(f); db.session.commit()
        flash("Food item added", "success")
        return redirect(url_for("menu.menu"))
    return render_template("menu/item_form.html", categories=cats)

@bp.route("/item/<int:item_id>/toggle")
@login_required
@roles_required("SUPERVISOR")
def item_toggle(item_id):
    item = db.session.get(FoodItem, item_id)
    item.is_available = not item.is_available
    db.session.commit()
    return redirect(url_for("menu.menu"))

@bp.route("/category/new", methods=["GET","POST"])
@login_required
@roles_required("SUPERVISOR")
def category_new():
    if request.method == "POST":
        name_en = request.form["name_en"]
        name_bn = request.form["name_bn"]
        sort_order = int(request.form.get("sort_order", 0))
        db.session.add(Category(name_en=name_en, name_bn=name_bn, sort_order=sort_order))
        db.session.commit()
        flash("Category added", "success")
        return redirect(url_for("admin.menu_admin"))
    return render_template("menu/category_form.html")

@bp.route("/schedule")
def schedule():
    today = d.today()

    # Order exactly as your card: Saturday → Friday
    dow_order = ["SATURDAY","SUNDAY","MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY"]

    # Compute the next calendar date for each DOW (used by Buy buttons)
    # Python weekday: Monday=0..Sunday=6; we map to names
    weekday_to_name = ["MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY","SATURDAY","SUNDAY"]
    def next_date_for(dow_name: str):
        idx = weekday_to_name.index(dow_name)  # 0-6
        offset = (idx - today.weekday()) % 7
        return (today + timedelta(days=offset)).isoformat()

    rows = []
    for dow in dow_order:
        lunch = db.session.query(MealPlan).filter_by(day_of_week=dow, time_slot="LUNCH").first()
        dinner = db.session.query(MealPlan).filter_by(day_of_week=dow, time_slot="DINNER").first()
        rows.append(dict(
            dow=dow.title(),
            lunch=lunch,
            dinner=dinner,
            next_date_lunch=next_date_for(dow),
            next_date_dinner=next_date_for(dow),
        ))
    return render_template("plan/schedule.html", days=rows)