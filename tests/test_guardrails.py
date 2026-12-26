from types import SimpleNamespace
from app.guardrails import validate_dish_for_user
def test_peanut_blocked():
    u=SimpleNamespace(diet="veg",allergens=["peanut"])
    d=SimpleNamespace(veg_type="veg",jain_friendly=False,allergens=["peanuts"])
    try: validate_dish_for_user(u,d)
    except ValueError: return
    assert False, "peanut-containing dish should be blocked"
def test_nonveg_blocked_for_veg():
    u=SimpleNamespace(diet="veg",allergens=[])
    d=SimpleNamespace(veg_type="nonveg",jain_friendly=False,allergens=[])
    try: validate_dish_for_user(u,d)
    except ValueError: return
    assert False, "nonveg dish should be blocked"
