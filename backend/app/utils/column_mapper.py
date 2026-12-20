"""Column classification and semantic role inference.

Works with arbitrary column names - infers roles (date, value/revenue,
profit, quantity, region, product, category, customer) from names and dtypes.
"""
import re
from dataclasses import dataclass, field

import pandas as pd

ROLE_PATTERNS: dict[str, list[str]] = {
    "date": [r"date", r"time", r"day", r"month", r"year", r"order_dt", r"timestamp", r"created"],
    "revenue": [r"revenue", r"sales", r"amount", r"total", r"price", r"value", r"turnover", r"gmv", r"income", r"payment"],
    "profit": [r"profit", r"margin", r"earnings", r"net_income", r"gross"],
    "quantity": [r"quant", r"qty", r"units", r"count", r"items", r"volume", r"num_"],
    "cost": [r"cost", r"expense", r"spend", r"cogs", r"discount"],
    "region": [r"region", r"country", r"state", r"city", r"location", r"area", r"territory", r"branch", r"store"],
    "product": [r"product", r"item", r"sku", r"model", r"service", r"goods"],
    "category": [r"category", r"type", r"segment", r"class", r"group", r"department", r"dept"],
    "customer": [r"customer", r"client", r"user_id", r"account", r"buyer", r"member"],
    "discount": [r"discount", r"promo", r"coupon", r"offer"],
}


@dataclass
class ColumnProfile:
    name: str
    dtype: str
    kind: str  # numeric | categorical | datetime | boolean | text
    missing: int
    unique: int
    samples: list
    role: str | None = None


@dataclass
class DatasetProfile:
    columns: list[ColumnProfile] = field(default_factory=list)
    roles: dict[str, str | None] = field(default_factory=dict)
    numeric_cols: list[str] = field(default_factory=list)
    categorical_cols: list[str] = field(default_factory=list)
    datetime_cols: list[str] = field(default_factory=list)
    n_rows: int = 0
    n_cols: int = 0
    n_duplicates: int = 0
    n_missing: int = 0

    def col(self, role: str) -> str | None:
        """Get the best column name for a semantic role."""
        return self.roles.get(role)


def _match_role(name: str) -> str | None:
    n = name.lower()
    for role, patterns in ROLE_PATTERNS.items():
        if any(re.search(p, n) for p in patterns):
            return role
    return None


def _kind(dtype: str) -> str:
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "datetime"
    if pd.api.types.is_bool_dtype(dtype):
        return "boolean"
    if pd.api.types.is_numeric_dtype(dtype):
        return "numeric"
    nunique = 0  # caller handles categorical vs text
    return "text"


def classify_kind(series: pd.Series, unique: int, n_rows: int) -> str:
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "datetime"
    if pd.api.types.is_bool_dtype(series.dtype):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series.dtype):
        return "numeric"
    # treat low-cardinality strings as categorical
    if unique <= max(20, int(n_rows * 0.05)):
        return "categorical"
    return "text"


def profile_dataframe(df: pd.DataFrame) -> DatasetProfile:
    prof = DatasetProfile(n_rows=len(df), n_cols=len(df.columns),
                          n_duplicates=int(df.duplicated().sum()),
                          n_missing=int(df.isna().sum().sum()))
    for col in df.columns:
        s = df[col]
        unique = int(s.nunique(dropna=True))
        kind = classify_kind(s, unique, len(df))
        samples = [str(v) for v in s.dropna().unique()[:5]]
        cp = ColumnProfile(
            name=str(col), dtype=str(s.dtype), kind=kind,
            missing=int(s.isna().sum()), unique=unique, samples=samples,
            role=_match_role(str(col)),
        )
        prof.columns.append(cp)
        if kind == "numeric":
            prof.numeric_cols.append(str(col))
        elif kind == "categorical":
            prof.categorical_cols.append(str(col))
        elif kind == "datetime":
            prof.datetime_cols.append(str(col))

    # Resolve roles: prefer pattern match, else first available column of right kind
    used: set[str] = set()

    def assign(role: str, kind: str | None = None) -> None:
        if prof.roles.get(role):
            return
        # 1) column whose name literally contains the role keyword (e.g. "revenue" in "total_revenue")
        for cp in prof.columns:
            if role in cp.name.lower() and cp.name not in used:
                prof.roles[role] = cp.name
                used.add(cp.name)
                return
        # 2) column pattern-matched to this role
        for cp in prof.columns:
            if cp.role == role and cp.name not in used:
                prof.roles[role] = cp.name
                used.add(cp.name)
                return
        # 3) first unused column of the expected kind
        for cp in prof.columns:
            if kind and cp.kind == kind and cp.name not in used:
                prof.roles[role] = cp.name
                used.add(cp.name)
                return

    for role in ["date", "revenue", "profit", "quantity", "cost", "region", "product", "category", "customer", "discount"]:
        assign(role, {"date": "datetime", "revenue": "numeric", "profit": "numeric",
                      "quantity": "numeric", "cost": "numeric", "region": "categorical",
                      "product": "categorical", "category": "categorical",
                      "customer": "categorical", "discount": "numeric"}.get(role))
    return prof
