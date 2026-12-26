from pathlib import Path
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select
from .db import Base, engine, get_db
from .models import User, Restaurant, Dish, Order
from .schemas import EvalProfile, EvalTokenResponse, Signup, Login, RestaurantSearch, AddItem, ChatStreamRequest
from .agent import format_sse, stream_agent_events
from .security import create_token, get_current_user, hash_password, verify_password
from .commerce import (
    search_restaurants as commerce_search_restaurants,
    get_menu as commerce_get_menu,
    add_item,
    cart_view,
    preview,
    place,
    track,
    cancel,
)
from .seed import seed

Base.metadata.create_all(bind=engine)
seed()
app=FastAPI(title="Twiggy Commerce API",version="0.2.0")
STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/health")
def health(): return {"ok":True,"service":"twiggy-commerce"}

@app.post("/api/eval/token", response_model=EvalTokenResponse)
def eval_token(profile:EvalProfile,db:Session=Depends(get_db)):
    user=User(diet=profile.diet,allergens=profile.allergens,city=profile.city,budget=profile.budget)
    db.add(user); db.commit(); db.refresh(user)
    return {"token":create_token(user.id)}

@app.post("/api/auth/signup")
def signup(body:Signup,db:Session=Depends(get_db)):
    if db.scalar(select(User).where(User.email==body.email)): raise HTTPException(409,"Email already registered")
    user=User(email=body.email,password_hash=hash_password(body.password),city=body.city,diet=body.diet,allergens=body.allergens,budget=body.budget,address=body.address)
    db.add(user); db.commit(); db.refresh(user)
    return {"token":create_token(user.id),"user_id":user.id}
@app.post("/api/auth/login")
def login(body:Login,db:Session=Depends(get_db)):
    user=db.scalar(select(User).where(User.email==body.email))
    if not user or not user.password_hash or not verify_password(body.password,user.password_hash): raise HTTPException(401,"Invalid credentials")
    return {"token":create_token(user.id),"user_id":user.id}
@app.get("/api/me")
def me(user:User=Depends(get_current_user)):
    return {"id":user.id,"diet":user.diet,"allergens":user.allergens,"city":user.city,"budget":user.budget,"address":user.address}

@app.get("/api/restaurants")
def search_restaurants(city:str|None=None,cuisine:str|None=None,veg:bool|None=None,max_price:int|None=None,min_rating:float|None=None,max_eta:int|None=None,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return commerce_search_restaurants(db,user,city=city,cuisine=cuisine,veg=veg,max_price=max_price,min_rating=min_rating,max_eta=max_eta)
@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return commerce_get_menu(db,restaurant_id)
@app.post("/api/cart/items")
def cart_add(body:AddItem,db:Session=Depends(get_db),user:User=Depends(get_current_user)):
    return add_item(db,user,body.dish_id,body.quantity)
@app.get("/api/cart")
def cart_get(db:Session=Depends(get_db),user:User=Depends(get_current_user)): return cart_view(db,user)
@app.post("/api/orders/preview")
def order_preview(db:Session=Depends(get_db),user:User=Depends(get_current_user)): return preview(db,user)
@app.post("/api/orders")
def order_place(confirmation_id:str,db:Session=Depends(get_db),user:User=Depends(get_current_user)): return place(db,user,confirmation_id)
@app.get("/api/orders/{order_id}")
def order_track(order_id:int,db:Session=Depends(get_db),user:User=Depends(get_current_user)): return track(db,user,order_id)
@app.post("/api/orders/{order_id}/cancel")
def order_cancel(order_id:int,db:Session=Depends(get_db),user:User=Depends(get_current_user)): return cancel(db,user,order_id)

@app.post("/api/chat/stream")
async def chat_stream(
    body: ChatStreamRequest,
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
):
    bearer_token = authorization.split(" ", 1)[1].strip() if authorization and " " in authorization else ""

    async def event_generator():
        async for evt in stream_agent_events(
            user=user,
            bearer_token=bearer_token,
            message=body.message,
            history=body.history,
            confirm_order=body.confirm_order,
            confirmation_id=body.confirmation_id,
        ):
            yield format_sse(evt["event"], evt["data"])

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
