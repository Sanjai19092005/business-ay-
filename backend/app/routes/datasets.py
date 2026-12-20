"""Dataset routes: upload, list, detail/preview, delete."""
from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_owned_dataset
from app.models import Dataset, User
from app.schemas import DatasetOut, DatasetPreview, ColumnInfo, dataset_to_out
from app.services import dataset_service

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.post("/upload", response_model=DatasetOut, status_code=201)
async def upload_dataset(file: UploadFile = File(...),
                         user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    ds = await dataset_service.save_upload(user.id, file, db)
    return dataset_to_out(ds)


@router.get("", response_model=list[DatasetOut])
def list_datasets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Dataset).where(Dataset.user_id == user.id)
                      .order_by(Dataset.upload_date.desc())).all()
    return [dataset_to_out(d) for d in rows]


@router.get("/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    ds = get_owned_dataset(dataset_id, user, db)
    return dataset_to_out(ds)


@router.get("/{dataset_id}/preview", response_model=DatasetPreview)
def preview_dataset(dataset_id: int, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    ds = get_owned_dataset(dataset_id, user, db)
    df = dataset_service.load_dataframe(ds)
    prev = dataset_service.preview_dataframe(df)
    prof = dataset_service.profile_from_metadata(ds.metadata_ or {})
    prev["column_info"] = [
        ColumnInfo(name=c.name, dtype=c.dtype, kind=c.kind, missing=c.missing,
                   unique=c.unique, samples=c.samples)
        for c in prof.columns
    ]
    return DatasetPreview(**prev)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    ds = get_owned_dataset(dataset_id, user, db)
    dataset_service.delete_dataset_files(ds)
    db.delete(ds)
    db.commit()
