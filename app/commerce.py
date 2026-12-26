import hashlib, json, math, secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import select
from fastapi import HTTPException
from .models import User, Restaurant, Dish, Cart, CartItem, Order, Confirmation
from .guardrails import validate_dish_for_user, enforce_budget
from .config import CONFIRMATION_TTL_SECONDS

def haversine_km(lat1, lon1, lat2, lon2):
    r=6371
    p1,p2=math.radians(lat1),math.radians(lat2)
    dp=math.radians(lat2-lat1); dl=math.radians(lon2-lon1)
    a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(a))
def travel_minutes(rest, user):
    if user.lat is None or user.lng is None: return 20
    km=haversine_km(rest.lat,rest.lng,user.lat,user.lng)
    return max(5, math.ceil(km/0.35))
def current_cart(db,user):
    cart=db.scalar(select(Cart).where(Cart.user_id==user.id,Cart.status=="ACTIVE").order_by(Cart.id.desc()))
    if not cart:
        cart=Cart(user_id=user.id); db.add(cart); db.commit(); db.refresh(cart)
    return cart
def cart_view(db,user):
    cart=current_cart(db,user)
    grouped: dict[tuple[str, str, int], dict] = {}
    total=0
    for item in db.scalars(select(CartItem).where(CartItem.cart_id==cart.id)):
        dish=db.get(Dish,item.dish_id); rest=db.get(Restaurant,dish.restaurant_id)
        key=(rest.id, dish.name.strip().lower(), dish.price)
        line_total=dish.price*item.quantity
        total+=line_total
        if key in grouped:
            grouped[key]["quantity"]+=item.quantity
            grouped[key]["line_total"]+=line_total
        else:
            grouped[key]={
                "dish_id":dish.id,
                "dish":dish.name,
                "restaurant_id":rest.id,
                "restaurant":rest.name,
                "quantity":item.quantity,
                "unit_price":dish.price,
                "line_total":line_total,
            }
    return {"cart_id":cart.id,"items":list(grouped.values()),"total":total,"currency":"INR"}
def search_restaurants(
    db: Session,
    user: User,
    city: str | None = None,
    cuisine: str | None = None,
    veg: bool | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    max_budget: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
) -> dict:
    q = select(Restaurant)
    target_city = city or user.city
    q = q.where(Restaurant.city.ilike(target_city))
    if cuisine:
        q = q.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        q = q.where(Restaurant.rating >= min_rating)

    effective_diet = (diet or "").lower()
    if veg is True and not effective_diet:
        effective_diet = "veg"

    rows = []
    for rest in db.scalars(q):
        if max_price is not None and rest.price_band > max_price:
            continue
        dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == rest.id)))
        if effective_diet == "veg":
            matching = [d for d in dishes if d.veg_type == "veg"]
        elif effective_diet == "jain":
            matching = [d for d in dishes if d.veg_type == "veg" and d.jain_friendly]
        elif effective_diet == "eggetarian":
            matching = [d for d in dishes if d.veg_type != "nonveg"]
        else:
            matching = dishes
        if effective_diet and not matching:
            continue
        if max_budget is not None:
            matching = [d for d in matching if d.price <= max_budget]
            if not matching:
                continue
        eta_pool = matching if matching else dishes
        eta = min((d.prep_minutes + travel_minutes(rest, user) for d in eta_pool), default=999)
        if max_eta is not None and eta > max_eta:
            continue
        rows.append({
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "rating": rest.rating,
            "is_open": rest.is_open,
            "eta_minutes": eta,
            "price_band": rest.price_band,
        })
    return {"restaurants": rows}

def get_menu(db: Session, restaurant_id: str) -> dict:
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise HTTPException(404, "Restaurant not found")
    dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id)))
    return {
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "is_open": rest.is_open,
        },
        "dishes": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
            }
            for d in dishes
        ],
    }

def _validate_dish(user: User, dish: Dish) -> None:
    try:
        validate_dish_for_user(user, dish)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

def _enforce_budget(total: int, user: User) -> None:
    try:
        enforce_budget(total, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

def add_item(db,user,dish_id,quantity):
    if quantity < 1 or quantity > 20:
        raise HTTPException(400, "Quantity must be between 1 and 20")
    dish=db.get(Dish,dish_id)
    if not dish: raise HTTPException(404,"Dish not found")
    _validate_dish(user,dish)
    rest=db.get(Restaurant,dish.restaurant_id)
    if not rest.is_open: raise HTTPException(409,"Restaurant is closed and cannot accept orders")
    cart=current_cart(db,user)
    existing_total=cart_view(db,user)["total"]
    new_total=existing_total+(dish.price*quantity)
    _enforce_budget(new_total,user)
    item=db.scalar(select(CartItem).where(CartItem.cart_id==cart.id,CartItem.dish_id==dish_id))
    if item: item.quantity+=quantity
    else: db.add(CartItem(cart_id=cart.id,dish_id=dish_id,quantity=quantity))
    db.commit()
    return cart_view(db,user)
def preview(db,user):
    view=cart_view(db,user)
    if not view["items"]: raise HTTPException(400,"Cart is empty")
    _enforce_budget(view["total"],user)
    # A cart must contain items from only one restaurant for this MVP.
    restaurant_ids={x["restaurant_id"] for x in view["items"]}
    if len(restaurant_ids)>1: raise HTTPException(400,"A single order can contain items from one restaurant only")
    rest=db.get(Restaurant,next(iter(restaurant_ids)))
    if not rest.is_open: raise HTTPException(409,"Restaurant is closed")
    fingerprint=hashlib.sha256(json.dumps(view["items"],sort_keys=True).encode()).hexdigest()
    confirmation_id=secrets.token_urlsafe(24)
    db.add(Confirmation(id=confirmation_id,user_id=user.id,cart_id=view["cart_id"],cart_fingerprint=fingerprint,total=view["total"],expires_at=datetime.now(timezone.utc)+timedelta(seconds=CONFIRMATION_TTL_SECONDS)))
    db.commit()
    return {"confirmation_id":confirmation_id,"expires_in_seconds":CONFIRMATION_TTL_SECONDS,"cart":view,"message":"Review this cart and explicitly confirm before placing the order."}
def place(db,user,confirmation_id):
    conf=db.get(Confirmation,confirmation_id)
    if not conf or conf.user_id!=user.id or conf.used: raise HTTPException(400,"Invalid, expired, or already-used confirmation id")
    exp=conf.expires_at
    if exp.tzinfo is None: exp=exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc): raise HTTPException(400,"Confirmation id expired; preview again")
    view=cart_view(db,user)
    fingerprint=hashlib.sha256(json.dumps(view["items"],sort_keys=True).encode()).hexdigest()
    if view["cart_id"]!=conf.cart_id or fingerprint!=conf.cart_fingerprint or view["total"]!=conf.total:
        raise HTTPException(409,"Cart changed after preview; preview again")
    _enforce_budget(view["total"],user)
    for item in db.scalars(select(CartItem).where(CartItem.cart_id==conf.cart_id)):
        dish=db.get(Dish,item.dish_id); _validate_dish(user,dish)
        rest=db.get(Restaurant,dish.restaurant_id)
        if not rest.is_open: raise HTTPException(409,"Restaurant closed before order placement")
    order=Order(user_id=user.id,total=view["total"],items_snapshot=view["items"],status="PLACED")
    conf.used=True
    cart=db.get(Cart,conf.cart_id); cart.status="CHECKED_OUT"
    db.add(order); db.commit(); db.refresh(order)
    return {"order_id":order.id,"status":order.status,"total":order.total,"items":order.items_snapshot}
def track(db,user,order_id):
    order=db.get(Order,order_id)
    if not order or order.user_id!=user.id: raise HTTPException(404,"Order not found")
    states=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
    created=order.created_at
    if created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
    age=(datetime.now(timezone.utc)-created).total_seconds()
    desired=states[min(int(age//30),4)]
    if states.index(desired)>states.index(order.status): order.status=desired; db.commit()
    return {"order_id":order.id,"status":order.status,"total":order.total}
def cancel(db,user,order_id):
    order=db.get(Order,order_id)
    if not order or order.user_id!=user.id: raise HTTPException(404,"Order not found")
    if order.status not in {"PLACED","ACCEPTED"}: raise HTTPException(409,"Order can no longer be cancelled")
    order.status="CANCELLED"; db.commit()
    return {"order_id":order.id,"status":order.status}
