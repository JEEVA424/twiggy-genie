from typing import Literal
from pydantic import BaseModel, Field, field_validator
class EvalProfile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    budget: int = Field(default=500, gt=0)

    @field_validator("city")
    @classmethod
    def city_must_not_be_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("city must not be blank")
        return stripped

class EvalTokenResponse(BaseModel):
    token: str
class Signup(BaseModel):
    email: str
    password: str = Field(min_length=8)
    city: str
    diet: Literal["veg","nonveg","jain","eggetarian"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = 500
    address: str | None = None
class Login(BaseModel):
    email: str
    password: str
class RestaurantSearch(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    veg: bool | None = None
    max_price: int | None = None
    min_rating: float | None = None
    max_eta: int | None = None
class AddItem(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)

class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    price_band: int

class RestaurantSearchResponse(BaseModel):
    restaurants: list[RestaurantSummary]

class RestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    is_open: bool

class DishInfo(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float

class MenuResponse(BaseModel):
    restaurant: RestaurantInfo
    dishes: list[DishInfo]

class CartItemInfo(BaseModel):
    dish_id: str
    dish: str
    restaurant_id: str
    restaurant: str
    quantity: int
    unit_price: int
    line_total: int

class CartResponse(BaseModel):
    cart_id: int
    items: list[CartItemInfo]
    total: int
    currency: str = "INR"

class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    cart: CartResponse
    message: str

class PlaceOrderResponse(BaseModel):
    order_id: int
    status: str
    total: int
    items: list[CartItemInfo]

class TrackOrderResponse(BaseModel):
    order_id: int
    status: str
    total: int

class CancelOrderResponse(BaseModel):
    order_id: int
    status: str

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)

class ChatStreamRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=40)
    confirm_order: bool = False
    confirmation_id: str | None = None
