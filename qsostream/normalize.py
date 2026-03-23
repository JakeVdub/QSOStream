from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import re

_DATE_RE = re.compile(r"^\d{8}$")
_TIME4_RE = re.compile(r"^\d{4}$")
_TIME6_RE = re.compile(r"^\d{6}$")
_FREQ_QUANT = Decimal("0.000001")


class ValidationError(Exception):
    pass


@dataclass
class CanonicalIdentity:
    station_callsign: str
    call: str
    qso_date: str
    time_on: str
    band: str
    mode_value: str
    freq: str

    def fingerprint(self) -> str:
        joined = "|".join(
            [
                self.station_callsign,
                self.call,
                self.qso_date,
                self.time_on,
                self.band,
                self.mode_value,
                self.freq,
            ]
        )
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def normalize_identity(fields: dict[str, str]) -> tuple[CanonicalIdentity, list[str]]:
    warnings: list[str] = []

    station_callsign = _required_upper(fields, "STATION_CALLSIGN")
    call = _required_upper(fields, "CALL")
    qso_date = _required_date(fields.get("QSO_DATE", ""))
    time_on, unusual_time = _required_time(fields.get("TIME_ON", ""))
    if unusual_time:
        warnings.append("TIME_ON was HHMM and normalized to HHMM00")

    band = _required_upper(fields, "BAND")
    mode_value = _mode_or_submode(fields)
    freq = _normalize_freq(fields.get("FREQ", ""))

    return (
        CanonicalIdentity(
            station_callsign=station_callsign,
            call=call,
            qso_date=qso_date,
            time_on=time_on,
            band=band,
            mode_value=mode_value,
            freq=freq,
        ),
        warnings,
    )


def _required_upper(fields: dict[str, str], key: str) -> str:
    value = fields.get(key, "").strip().upper()
    if not value:
        raise ValidationError(f"Missing required field: {key}")
    return value


def _required_date(value: str) -> str:
    normalized = value.strip()
    if not _DATE_RE.match(normalized):
        raise ValidationError("QSO_DATE must be YYYYMMDD")
    return normalized


def _required_time(value: str) -> tuple[str, bool]:
    normalized = value.strip()
    if _TIME6_RE.match(normalized):
        return normalized, False
    if _TIME4_RE.match(normalized):
        return f"{normalized}00", True
    raise ValidationError("TIME_ON must be HHMMSS or HHMM")


def _mode_or_submode(fields: dict[str, str]) -> str:
    submode = fields.get("SUBMODE", "").strip().upper()
    if submode:
        return submode
    mode = fields.get("MODE", "").strip().upper()
    if not mode:
        raise ValidationError("Missing required field: MODE or SUBMODE")
    return mode


def _normalize_freq(freq_value: str) -> str:
    cleaned = freq_value.strip()
    if not cleaned:
        return ""
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationError(f"Invalid FREQ value: {freq_value!r}") from exc
    return f"{dec.quantize(_FREQ_QUANT):.6f}"


def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
