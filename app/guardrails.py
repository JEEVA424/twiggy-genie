from .models import User, Dish
def validate_dish_for_user(user: User, dish: Dish) -> None:
    diet = (user.diet or "").lower()
    if diet in {"veg", "jain"} and dish.veg_type != "veg":
        raise ValueError("Dish violates the user's diet.")
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        raise ValueError("Dish violates the user's eggetarian diet.")
    if diet == "jain" and not dish.jain_friendly:
        raise ValueError("Dish is not marked Jain-friendly.")
    blocked = {a.strip().lower().rstrip("s") for a in (user.allergens or [])}
    found = blocked.intersection({a.strip().lower().rstrip("s") for a in (dish.allergens or [])})
    if found: raise ValueError("Dish contains a user allergen: " + ", ".join(sorted(found)))
def enforce_budget(total: int, user: User) -> None:
    if total > 2000: raise ValueError("Order exceeds ₹2,000; explicit reconfirmation is required.")
    if total > user.budget: raise ValueError(f"Order exceeds configured budget ₹{user.budget}.")
