from .models import MealPlan
from decimal import Decimal

def upsert_plan(dow, slot, items, choices, price, note="Rice & Lentils common"):
    p = MealPlan.query.filter_by(day_of_week=dow, time_slot=slot).first()
    if not p:
        p = MealPlan(day_of_week=dow, time_slot=slot, items_text=items, choices_text=choices, price=price, note=note)
        db.session.add(p)
    else:
        p.items_text, p.choices_text, p.price, p.note = items, choices, price, note

# Prices: set defaults (adjust any time in admin)
L_PRICE = Decimal("60.00")
D_PRICE = Decimal("60.00")
FEAST_PRICE = Decimal("120.00")

# SATURDAY
upsert_plan("SATURDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("SATURDAY","DINNER","Chicken/Egg", "CHICKEN|EGG", D_PRICE)
# SUNDAY
upsert_plan("SUNDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("SUNDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)
# MONDAY
upsert_plan("MONDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("MONDAY","DINNER","Khichuri, Fried Egg", None, D_PRICE)
# TUESDAY
upsert_plan("TUESDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("TUESDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)
# WEDNESDAY
upsert_plan("WEDNESDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("WEDNESDAY","DINNER","Chicken/Egg", "CHICKEN|EGG", D_PRICE)
# THURSDAY
upsert_plan("THURSDAY","LUNCH","Feast, Vegetables", None, FEAST_PRICE, note="Rice & Lentils common; Feast day")
upsert_plan("THURSDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)
# FRIDAY
upsert_plan("FRIDAY","LUNCH","Chicken/Fish, Vegetables", "CHICKEN|FISH", L_PRICE)
upsert_plan("FRIDAY","DINNER","Chicken/Fish", "CHICKEN|FISH", D_PRICE)

db.session.commit()