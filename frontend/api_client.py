"""Thin API client for the FastAPI backend."""
import os

import requests

API_BASE = os.environ.get("API_BASE_URL", "http://localhost:8000")


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


def _request(method: str, path: str, token: str | None = None, **kwargs) -> requests.Response:
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.request(method, f"{API_BASE}{path}", headers=headers,
                            timeout=120, **kwargs)
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:  # noqa: BLE001
            detail = resp.text
        raise ApiError(resp.status_code, str(detail))
    return resp


def register(full_name: str, email: str, password: str, confirm: str) -> dict:
    return _request("POST", "/auth/register", json={
        "full_name": full_name, "email": email,
        "password": password, "confirm_password": confirm,
    }).json()


def login(email: str, password: str) -> dict:
    return _request("POST", "/auth/token", json={"email": email, "password": password}).json()


def me(token: str) -> dict:
    return _request("GET", "/auth/me", token=token).json()


def upload_dataset(token: str, file_path: str, filename: str) -> dict:
    with open(file_path, "rb") as f:
        return _request("POST", "/datasets/upload", token=token,
                        files={"file": (filename, f)}).json()


def list_datasets(token: str) -> list:
    return _request("GET", "/datasets", token=token).json()


def dataset_preview(token: str, dataset_id: int) -> dict:
    return _request("GET", f"/datasets/{dataset_id}/preview", token=token).json()


def delete_dataset(token: str, dataset_id: int) -> None:
    _request("DELETE", f"/datasets/{dataset_id}", token=token)


def overview(token: str, dataset_id: int) -> dict:
    return _request("GET", f"/analytics/overview/{dataset_id}", token=token).json()


def summary(token: str, dataset_id: int) -> dict:
    return _request("GET", f"/analytics/summary/{dataset_id}", token=token).json()


def analyze(token: str, dataset_id: int, tool: str, params: dict | None = None) -> dict:
    return _request("POST", "/analytics/analyze", token=token,
                    json={"dataset_id": dataset_id, "tool": tool,
                          "params": params or {}}).json()


def ask(token: str, question: str, dataset_id: int | None = None) -> dict:
    payload = {"question": question}
    if dataset_id:
        payload["dataset_id"] = dataset_id
    return _request("POST", "/ai/ask", token=token, json=payload).json()


def ai_history(token: str) -> list:
    return _request("GET", "/ai/history", token=token).json()


def generate_report(token: str, dataset_id: int, name: str | None = None) -> dict:
    payload = {"dataset_id": dataset_id}
    if name:
        payload["report_name"] = name
    return _request("POST", "/reports/generate", token=token, json=payload).json()


def list_reports(token: str) -> list:
    return _request("GET", "/reports", token=token).json()


def report_download_url(report_id: int) -> str:
    return f"{API_BASE}/reports/{report_id}/download"


def download_report(token: str, report_id: int) -> bytes:
    return _request("GET", f"/reports/{report_id}/download", token=token).content
