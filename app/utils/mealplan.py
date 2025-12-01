# app/utils/mealplan.py
from datetime import date
from ..extensions import db
from ..models import MealPlan

DAYS = ["MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY","SATURDAY","SUNDAY"]

def dow_name(d: date) -> str:
    # Python: Monday=0 ... Sunday=6 ; your card starts Saturday, but we’ll map correctly
    return DAYS[d.weekday()]

def get_plan_for(d: date, slot: str) -> MealPlan | None:
    # slot must be "LUNCH" or "DINNER"
    return db.session.query(MealPlan).filter_by(day_of_week=dow_name(d), time_slot=slot).first()

def choices_list(plan: MealPlan):
    if not plan or not plan.choices_text:
        return []
    return [s.strip().upper() for s in plan.choices_text.split("|") if s.strip()]