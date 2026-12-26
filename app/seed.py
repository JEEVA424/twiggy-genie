import json
from pathlib import Path
from sqlalchemy import select
from .db import Base, engine, SessionLocal
from .models import Restaurant, Dish
DATA=Path(__file__).resolve().parent.parent/"data"
def seed():
    Base.metadata.create_all(bind=engine)
    db=SessionLocal()
    try:
        if db.scalar(select(Restaurant.id).limit(1)): return
        restaurants=json.loads((DATA/"restaurants.json").read_text(encoding="utf-8"))
        dishes=json.loads((DATA/"dishes.json").read_text(encoding="utf-8"))
        for x in restaurants: db.add(Restaurant(**x))
        for x in dishes: db.add(Dish(**x))
        db.commit()
    finally: db.close()
if __name__=="__main__": seed()
