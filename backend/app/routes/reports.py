"""Report routes: generate PDF, list, download."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user, get_owned_dataset
from app.models import Report, User
from app.schemas import ReportOut, ReportRequest
from app.services import dataset_service
from app.services.report_service import generate_report
from app.utils.column_mapper import profile_dataframe

router = APIRouter(prefix="/reports", tags=["reports"])
settings = get_settings()


@router.post("/generate", response_model=ReportOut, status_code=201)
def generate(payload: ReportRequest, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    ds = get_owned_dataset(payload.dataset_id, user, db)
    df = dataset_service.load_dataframe(ds)
    prof = profile_dataframe(df)
    report_name = payload.report_name or f"{ds.dataset_name}_report"

    try:
        path = generate_report(df, prof, ds.dataset_name, user.full_name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Report generation failed: {exc}")

    report = Report(user_id=user.id, dataset_id=ds.id,
                    report_name=report_name, file_location=str(path))
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("", response_model=list[ReportOut])
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Report).where(Report.user_id == user.id)
        .order_by(Report.created_at.desc())
    ).all()
    return rows


@router.get("/{report_id}/download")
def download(report_id: int, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    report = db.get(Report, report_id)
    if report is None or report.user_id != user.id:
        raise HTTPException(404, "Report not found")
    path = Path(report.file_location)
    if not path.exists():
        raise HTTPException(404, "Report file missing")
    return FileResponse(path, media_type="application/pdf",
                        filename=path.name)
