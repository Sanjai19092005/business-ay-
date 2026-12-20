"""AI analyst routes: natural-language Q&A + history."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_owned_dataset
from app.models import AnalysisHistory, Dataset, User
from app.schemas import AskRequest, AskResponse
from app.services import dataset_service
from app.services.analytics_engine import TOOLS
from app.services.llm_service import (
    llm_explain, llm_route, rule_route, synthesize_answer,
)

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest, user: User = Depends(get_current_user),
        db: Session = Depends(get_db)):
    # resolve dataset: explicit id, else latest dataset of the user
    if payload.dataset_id:
        ds = get_owned_dataset(payload.dataset_id, user, db)
    else:
        ds = db.scalar(
            select(Dataset).where(Dataset.user_id == user.id)
            .order_by(Dataset.upload_date.desc()).limit(1)
        )
        if ds is None:
            raise HTTPException(400, "No dataset found. Upload a dataset first or pass dataset_id.")

    df = dataset_service.load_dataframe(ds)
    prof = dataset_service.profile_from_metadata(ds.metadata_ or {})

    routed = llm_route(payload.question, prof)
    llm_used = routed is not None
    if routed:
        tool, params, hint = routed
    else:
        tool, params = rule_route(payload.question, prof)
        hint = None

    if tool not in TOOLS:
        tool, params = "kpis", {}

    out = TOOLS[tool](df, prof, params)

    answer = None
    if llm_used:
        answer = llm_explain(payload.question, tool, out, hint)
    if not answer:
        answer = synthesize_answer(payload.question, tool, params, out, llm_used, hint)

    # persist to analysis history
    history = AnalysisHistory(
        user_id=user.id, dataset_id=ds.id, question=payload.question,
        analysis_result={
            "tool": tool, "params": params,
            "result": out.get("result"), "llm_used": llm_used,
        },
    )
    db.add(history)
    db.commit()
    db.refresh(history)

    return AskResponse(
        answer=answer, tool_used=tool, tool_result=out.get("result"),
        chart=out.get("chart"), llm_used=llm_used, history_id=history.id,
    )


@router.get("/history")
def history(user: User = Depends(get_current_user), db: Session = Depends(get_db),
            limit: int = 50):
    rows = db.scalars(
        select(AnalysisHistory).where(AnalysisHistory.user_id == user.id)
        .order_by(AnalysisHistory.created_at.desc()).limit(min(limit, 200))
    ).all()
    return [
        {
            "id": r.id, "dataset_id": r.dataset_id, "question": r.question,
            "tool": (r.analysis_result or {}).get("tool"),
            "llm_used": (r.analysis_result or {}).get("llm_used", False),
            "created_at": r.created_at,
        }
        for r in rows
    ]
