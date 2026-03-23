from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UploadResult:
    ok: bool
    duplicate: bool
    detail: str


def create_client(api_key: str, user_agent: str):
    from qrz_logbook_client import QRZClient

    return QRZClient(api_key=api_key, user_agent=user_agent)


def upload_adif_record(client, raw_adif: str) -> UploadResult:
    response = client.insert_record(raw_adif)
    if _is_duplicate(response):
        return UploadResult(ok=True, duplicate=True, detail="duplicate")
    if _looks_like_error(response):
        return UploadResult(ok=False, duplicate=False, detail=_extract_text(response))
    return UploadResult(ok=True, duplicate=False, detail=_extract_text(response))


def is_duplicate_exception(exc: Exception) -> bool:
    return "duplicate" in str(exc).lower()


def _is_duplicate(response: object) -> bool:
    return "duplicate" in _extract_text(response).lower()


def _looks_like_error(response: object) -> bool:
    if isinstance(response, dict):
        qrz_result = str(response.get("RESULT", "")).upper()
        if qrz_result in {"FAIL", "AUTH"}:
            return True
        if response.get("ok") is False:
            return True
        for key in ("status", "result"):
            value = response.get(key)
            if isinstance(value, str) and value.lower() in {"error", "failed", "failure"}:
                return True
        for key in ("error", "message"):
            value = response.get(key)
            if isinstance(value, str) and value.strip() and "duplicate" not in value.lower():
                lowered = value.lower()
                if any(word in lowered for word in ("error", "failed", "invalid")):
                    return True
    return False


def _extract_text(response: object) -> str:
    if isinstance(response, dict):
        return " ".join(str(v) for v in response.values())
    return str(response)
