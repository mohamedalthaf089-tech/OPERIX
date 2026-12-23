import re
from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


def _day(value: str) -> str:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError("has to be a real date") from None
    if not 2000 <= day.year <= 2100:
        raise ValueError("has to be between the years 2000 and 2100")
    return day.isoformat()


def _time(value: str) -> str:
    if value and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("has to be a time like 08:30")
    return value


def _email(value: str) -> str:
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("has to be a full address, like name@company.com")
    return value


# Dates are stored and compared as YYYY-MM-DD text, and times as HH:MM. An empty time means "no time".
Day = Annotated[str, AfterValidator(_day)]
Time = Annotated[str, AfterValidator(_time)]
Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]
# The one kind of text that isn't trimmed, because a space can be part of a password.
NewPassword = Annotated[str, StringConstraints(strip_whitespace=False, min_length=6, max_length=128)]
ShortText = Annotated[str, Field(min_length=1, max_length=80)]
LongText = Annotated[str, Field(max_length=2000)]
# Without an upper limit, one absurd number breaks every total it is part of, for everyone.
MAX_NUMBER = 1_000_000_000
Amount = Annotated[float, Field(ge=0, le=MAX_NUMBER)]
Quantity = Annotated[int, Field(ge=0, le=MAX_NUMBER)]
RecordId = Annotated[int, Field(ge=1, le=2**63 - 1)]  # the largest number SQLite can look up


class RequestModel(BaseModel):
    """Text is trimmed before its length is checked, so a name made of spaces counts as empty."""

    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False)


PLAIN_ERRORS = {
    "missing": "is missing",
    "string_too_short": "needs at least {min_length} characters",
    "string_too_long": "can't be longer than {max_length} characters",
    "greater_than_equal": "can't be less than {ge:,.0f}",
    "less_than_equal": "can't be more than {le:,.0f}",
    "finite_number": "has to be a normal number",
}


def explain_error(error: dict) -> str:
    """Turn one validation error into a sentence that fits on the form it came from."""
    field, kind, context = error["loc"][-1], error["type"], error.get("ctx", {})
    if not isinstance(field, str):
        return error["msg"]
    label = {"sku": "SKU"}.get(field, field.replace("_", " ").capitalize())
    if kind == "value_error":  # from the checks at the top of this file
        return f"{label} {context['error']}."
    if kind == "string_too_short" and not str(error["input"]).strip():
        return f"{label} can't be empty."
    if kind in PLAIN_ERRORS:
        return f"{label} {PLAIN_ERRORS[kind].format(**context)}."
    return f"{label}: {error['msg']}."


class LoginRequest(RequestModel):
    email: str = Field(max_length=254)
    password: Annotated[str, StringConstraints(strip_whitespace=False, max_length=128)]


class RegisterRequest(RequestModel):
    email: Email
    full_name: str = Field(min_length=2, max_length=100)
    password: NewPassword
    department: ShortText = "Operations"


class ForgotPasswordRequest(RequestModel):
    email: str = Field(max_length=254)


class ResetPasswordRequest(RequestModel):
    token: str = Field(max_length=200)
    new_password: NewPassword


class ContactInquiry(RequestModel):
    name: str = Field(min_length=2, max_length=100)
    email: Email
    company: str = Field(max_length=150)
    message: str = Field(min_length=2, max_length=2000)


class ProfileUpdateRequest(RequestModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    department: Optional[ShortText] = None


class UserAccessUpdate(RequestModel):
    role: Optional[Literal["administrator", "manager", "staff"]] = None
    is_active: Optional[bool] = None


class ProductCreate(RequestModel):
    name: str = Field(min_length=2, max_length=150)
    sku: str = Field(min_length=2, max_length=60)
    category: str = Field(min_length=2, max_length=80)
    quantity: Quantity
    unit_price: Amount
    reorder_threshold: Quantity
    unit: ShortText = "units"
    location: ShortText = "Main Warehouse"
    supplier_id: Optional[RecordId] = None


class ProductUpdate(RequestModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    sku: Optional[str] = Field(default=None, min_length=2, max_length=60)
    category: Optional[str] = Field(default=None, min_length=2, max_length=80)
    unit_price: Optional[Amount] = None
    reorder_threshold: Optional[Quantity] = None
    unit: Optional[ShortText] = None
    location: Optional[ShortText] = None
    supplier_id: Optional[RecordId] = None


class StockOperationRequest(RequestModel):
    transaction_type: Literal["stock_in", "stock_out", "adjustment"]
    quantity: Quantity = Field(description="How many to add or take away; for an adjustment, the new count")
    reason: str = Field(min_length=2, max_length=250)


class CustomerCreate(RequestModel):
    company_name: str = Field(min_length=2, max_length=150)
    contact_name: str = Field(min_length=2, max_length=120)
    email: Email
    phone: ShortText
    status: Literal["lead", "prospect", "active", "at_risk", "inactive"] = "lead"
    enquiry_topic: str = Field(min_length=2, max_length=250)
    follow_up_date: Day
    estimated_value: Amount = 0.0
    notes: LongText = ""


class CustomerUpdate(RequestModel):
    company_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    contact_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    email: Optional[Email] = None
    phone: Optional[ShortText] = None
    status: Optional[Literal["lead", "prospect", "active", "at_risk", "inactive"]] = None
    enquiry_topic: Optional[str] = Field(default=None, min_length=2, max_length=250)
    follow_up_date: Optional[Day] = None
    estimated_value: Optional[Amount] = None
    notes: Optional[LongText] = None


class InteractionCreate(RequestModel):
    interaction_type: Literal["call", "email", "meeting", "enquiry", "follow_up"]
    summary: str = Field(min_length=2, max_length=400)
    outcome: str = Field(default="", max_length=400)
    next_follow_up_date: Optional[Day] = None


class EmployeeCreate(RequestModel):
    employee_code: str = Field(min_length=2, max_length=40)
    full_name: str = Field(min_length=2, max_length=120)
    email: Email
    department: ShortText
    designation: ShortText
    status: Literal["active", "on_leave", "inactive"] = "active"


class AttendanceActionRequest(RequestModel):
    employee_id: RecordId
    attendance_date: Optional[Day] = None
    action: Literal["check_in", "check_out", "correct"]
    status: Optional[Literal["present", "absent", "late", "half_day"]] = None
    check_in: Optional[Time] = None
    check_out: Optional[Time] = None
    notes: str = Field(default="", max_length=400)


class SupplierCreate(RequestModel):
    name: str = Field(min_length=2, max_length=150)
    contact_name: ShortText
    email: Email
    phone: ShortText
    country: ShortText = "USA"
    lead_time_days: int = Field(default=7, ge=1, le=3650)
    rating: float = Field(default=4.5, ge=1.0, le=5.0)
    status: Literal["active", "preferred", "under_review"] = "active"


class OrderCreate(RequestModel):
    supplier_id: Optional[RecordId] = None
    order_number: str = Field(min_length=2, max_length=60)
    title: str = Field(min_length=2, max_length=150)
    items_summary: str = Field(min_length=1, max_length=400)
    total_amount: Amount
    expected_delivery_date: Day
    carrier: ShortText = "Operix Freight"
    tracking_code: Optional[ShortText] = None
    notes: LongText = ""


class OrderStatusUpdate(RequestModel):
    status: Optional[Literal["placed", "processing", "dispatched", "in_transit", "delivered", "delayed"]] = None
    notes: Optional[LongText] = None
    expected_delivery_date: Optional[Day] = None
