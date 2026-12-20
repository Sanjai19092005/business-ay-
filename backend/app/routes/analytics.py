"""Analytics routes: overview KPIs, statistical summary, direct tool calls."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_owned_dataset
from app.models import User
from app.services import dataset_service
from app.services.analytics_engine import (
    TOOLS, compute_kpis, statistical_summary, _json_safe,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


class AnalyzeRequest(BaseModel):
    dataset_id: int
    tool: str = Field(description="One of: " + ", ".join(TOOLS.keys()))
    params: dict[str, Any] = Field(default_factory=dict)


@router.get("/overview/{dataset_id}")
def overview(dataset_id: int, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    ds = get_owned_dataset(dataset_id, user, db)
    df = dataset_service.load_dataframe(ds)
    prof = dataset_service.profile_from_metadata(ds.metadata_ or {})
    kpis = compute_kpis(df, prof)
    meta = ds.metadata_ or {}
    return {
        "dataset": {"id": ds.id, "name": ds.dataset_name, "type": ds.file_type},
        "profile": meta.get("profile", {}),
        "kpis": kpis,
    }


@router.get("/summary/{dataset_id}")
def summary(dataset_id: int, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    ds = get_owned_dataset(dataset_id, user, db)
    df = dataset_service.load_dataframe(ds)
    return _json_safe(statistical_summary(df))


@router.post("/analyze")
def analyze(payload: AnalyzeRequest, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    if payload.tool not in TOOLS:
        raise HTTPException(400, f"Unknown tool '{payload.tool}'. Allowed: {', '.join(TOOLS)}")
    ds = get_owned_dataset(payload.dataset_id, user, db)
    df = dataset_service.load_dataframe(ds)
    prof = dataset_service.profile_from_metadata(ds.metadata_ or {})
    out = TOOLS[payload.tool](df, prof, payload.params)
    return {"tool": payload.tool, "params": payload.params, **out}
