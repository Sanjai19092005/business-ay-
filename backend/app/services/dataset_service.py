"""Dataset loading, profiling and persistence."""
import json
import re
import uuid
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dataset
from app.utils.column_mapper import DatasetProfile, profile_dataframe

settings = get_settings()
ALLOWED_EXT = {e.strip().lower() for e in settings.allowed_extensions.split(",") if e.strip()}
MAX_BYTES = settings.max_upload_mb * 1024 * 1024


def _safe_name(name: str) -> str:
    name = Path(name).stem
    name = re.sub(r"[^\w\-. ]+", "_", name).strip() or "dataset"
    return name[:120]


async def save_upload(user_id: int, file: UploadFile, db: Session) -> Dataset:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXT))}")

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(400, "Uploaded file is empty")
    if len(content) > MAX_BYTES:
        raise HTTPException(400, f"File exceeds {settings.max_upload_mb} MB limit")

    user_dir = settings.upload_dir / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex[:12]
    stored_name = f"{file_id}{ext}"
    file_path = user_dir / stored_name
    file_path.write_bytes(content)

    # Load + light cleaning
    try:
        df = _read_file(file_path, ext.lstrip("."))
    except Exception as exc:  # noqa: BLE001
        file_path.unlink(missing_ok=True)
        raise HTTPException(400, f"Could not parse file: {exc}")

    df = light_clean(df)
    prof = profile_dataframe(df)

    ds = Dataset(
        user_id=user_id,
        dataset_name=_safe_name(file.filename or stored_name),
        file_type=ext.lstrip("."),
        file_path=str(file_path),
        metadata_={
            "original_filename": file.filename,
            "profile": profile_to_dict(prof),
            "cleaned_rows": int(len(df)),
        },
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


def _read_file(path: Path, file_type: str) -> pd.DataFrame:
    if file_type == "csv":
        for enc in ("utf-8", "latin-1", "cp1252"):
            try:
                return pd.read_csv(path, encoding=enc)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(path)
    return pd.read_excel(path)


def load_dataframe(dataset: Dataset) -> pd.DataFrame:
    path = Path(dataset.file_path)
    if not path.exists():
        raise HTTPException(404, "Dataset file missing on disk")
    return _read_file(path, dataset.file_type)


def light_clean(df: pd.DataFrame) -> pd.DataFrame:
    """Standardize column names, drop fully-empty columns, coerce dtypes."""
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(axis=1, how="all")
    df = df.dropna(axis=0, how="all")
    # Convert object columns that look like dates/numbers
    for col in df.columns:
        if df[col].dtype == object:
            converted = pd.to_numeric(df[col], errors="ignore")
            if converted.notna().sum() > df[col].notna().sum() * 0.8 and converted.dtype != object:
                df[col] = converted
                continue
            try:
                dt = pd.to_datetime(df[col], errors="raise", format="mixed")
                if dt.notna().sum() >= df[col].notna().sum() * 0.8:
                    df[col] = dt
            except (ValueError, TypeError):
                pass
    return df


def delete_dataset_files(dataset: Dataset) -> None:
    Path(dataset.file_path).unlink(missing_ok=True)


def profile_to_dict(prof: DatasetProfile) -> dict:
    return {
        "n_rows": prof.n_rows,
        "n_cols": prof.n_cols,
        "n_duplicates": prof.n_duplicates,
        "n_missing": prof.n_missing,
        "roles": prof.roles,
        "numeric_cols": prof.numeric_cols,
        "categorical_cols": prof.categorical_cols,
        "datetime_cols": prof.datetime_cols,
        "columns": [
            {
                "name": c.name, "dtype": c.dtype, "kind": c.kind,
                "missing": c.missing, "unique": c.unique, "samples": c.samples,
                "role": c.role,
            }
            for c in prof.columns
        ],
    }


def profile_from_metadata(metadata: dict) -> DatasetProfile:
    """Rebuild a lightweight DatasetProfile from stored metadata."""
    p = metadata.get("profile", {})
    prof = DatasetProfile(
        n_rows=p.get("n_rows", 0), n_cols=p.get("n_cols", 0),
        n_duplicates=p.get("n_duplicates", 0), n_missing=p.get("n_missing", 0),
        roles=p.get("roles", {}),
        numeric_cols=p.get("numeric_cols", []),
        categorical_cols=p.get("categorical_cols", []),
        datetime_cols=p.get("datetime_cols", []),
    )
    from app.utils.column_mapper import ColumnProfile

    for c in p.get("columns", []):
        prof.columns.append(ColumnProfile(
            name=c["name"], dtype=c.get("dtype", ""), kind=c.get("kind", "text"),
            missing=c.get("missing", 0), unique=c.get("unique", 0),
            samples=c.get("samples", []), role=c.get("role"),
        ))
    return prof


def preview_dataframe(df: pd.DataFrame, n: int = 50) -> dict:
    sample = df.head(n)
    sample = sample.where(pd.notnull(sample), None)
    rows = json.loads(sample.to_json(orient="records", date_format="iso"))
    return {
        "columns": [str(c) for c in df.columns],
        "rows": rows,
        "total_rows": int(len(df)),
        "total_cols": int(len(df.columns)),
    }
