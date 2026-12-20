"""Pydantic request/response schemas."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str

    def passwords_match(self) -> bool:
        return self.password == self.confirm_password


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: int
    full_name: str
    email: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Datasets ----------
class DatasetOut(BaseModel):
    id: int
    dataset_name: str
    file_type: str
    upload_date: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


def dataset_to_out(ds) -> DatasetOut:
    return DatasetOut(
        id=ds.id,
        dataset_name=ds.dataset_name,
        file_type=ds.file_type,
        upload_date=ds.upload_date,
        metadata=ds.metadata_ or {},
    )


class ColumnInfo(BaseModel):
    name: str
    dtype: str
    kind: str  # numeric | categorical | datetime | boolean | text
    missing: int
    unique: int
    samples: list[Any]


class DatasetPreview(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    total_cols: int
    column_info: list[ColumnInfo]


# ---------- Analytics ----------
class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    dataset_id: int | None = None


class AskResponse(BaseModel):
    answer: str
    tool_used: str | None = None
    tool_result: Any = None
    chart: dict[str, Any] | None = None
    llm_used: bool = False
    history_id: int | None = None
    saved: bool = False


class ReportRequest(BaseModel):
    dataset_id: int
    report_name: str | None = None


class ReportOut(BaseModel):
    id: int
    dataset_id: int
    report_name: str
    created_at: datetime

    model_config = {"from_attributes": True}
