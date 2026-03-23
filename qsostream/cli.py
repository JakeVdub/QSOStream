from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from typing import Callable
from getpass import getpass
import json
import os
from pathlib import Path
import time

from qsostream.adif import ADIStreamParser, parse_record_fields
from qsostream.normalize import ValidationError, normalize_identity, utc_now_iso
from qsostream.state import StateStore, WatchState
from qsostream.uploader import create_client, is_duplicate_exception, upload_adif_record


DEFAULT_DB_PATH = Path("state/qso_uploader.db")
DEFAULT_FAILURE_PATH = Path("state/failed_qsos.jsonl")
DEFAULT_POLL_INTERVAL = 1.0
DEFAULT_METRICS_INTERVAL = 3.0
DEFAULT_RETRY_DELAY = 15.0
MAX_ADDITIONAL_ATTEMPTS = 2
_MAX_LOG_LINES = 10


@dataclass
class Metrics:
    processed: int = 0
    uploaded: int = 0
    skipped_duplicates: int = 0
    failed: int = 0
    recent_logs: list[str] = field(default_factory=list)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="QSOStream ADIF to QRZ uploader")
    subparsers = parser.add_subparsers(dest="command", required=True)

    watch = subparsers.add_parser("watch", help="Run live ADIF watcher and uploader")
    watch.add_argument("--adi-path", required=True, help="Path to ADIF .adi log file")
    watch.add_argument("--callsign", required=True, help="Your station callsign")
    watch.add_argument("--state-path", default=str(DEFAULT_DB_PATH), help="Path to SQLite state DB")
    watch.add_argument(
        "--failure-path",
        default=str(DEFAULT_FAILURE_PATH),
        help="Path to append-only JSONL failure log",
    )
    watch.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    watch.add_argument("--metrics-interval", type=float, default=DEFAULT_METRICS_INTERVAL)
    watch.add_argument("--retry-delay", type=float, default=DEFAULT_RETRY_DELAY)

    retry_cmd = subparsers.add_parser(
        "retry-failures", help="Retry failed uploads and compact failure file"
    )
    retry_cmd.add_argument("--callsign", required=True, help="Your station callsign")
    retry_cmd.add_argument("--state-path", default=str(DEFAULT_DB_PATH), help="Path to SQLite state DB")
    retry_cmd.add_argument(
        "--failure-path",
        default=str(DEFAULT_FAILURE_PATH),
        help="Path to append-only JSONL failure log",
    )
    retry_cmd.add_argument("--retry-delay", type=float, default=DEFAULT_RETRY_DELAY)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "watch":
        return _run_watch(args)
    if args.command == "retry-failures":
        return _run_retry_failures(args)
    raise SystemExit(f"Unknown command: {args.command}")


def _build_client(callsign: str):
    api_key = os.environ.get("QRZ_API_TOKEN")
    if not api_key:
        api_key = getpass("Enter QRZ API token: ").strip()
    if not api_key:
        raise SystemExit("QRZ API token is required.")

    callsign = callsign.strip().upper()
    user_agent = f"QSOStream ({callsign})"

    client = create_client(api_key=api_key, user_agent=user_agent)
    try:
        status_response = client.status()
        print(f"QRZ status check: {status_response}")
    except Exception as exc:
        raise SystemExit(f"QRZ API health check failed: {exc}") from exc
    return client


def _run_watch(args: argparse.Namespace) -> int:
    client = _build_client(args.callsign)

    adi_path = Path(args.adi_path)
    state = StateStore(Path(args.state_path))
    failure_path = Path(args.failure_path)
    failure_path.parent.mkdir(parents=True, exist_ok=True)

    watch_state = state.get_watch_state()
    if watch_state and watch_state.file_path == str(adi_path):
        parser = ADIStreamParser(
            header_consumed=watch_state.header_consumed,
            buffer=watch_state.parser_buffer,
        )
        offset_bytes = watch_state.offset_bytes
        known_device = watch_state.file_device
        known_inode = watch_state.file_inode
    else:
        parser = ADIStreamParser()
        offset_bytes = 0
        known_device = None
        known_inode = None

    metrics = Metrics()
    next_metrics_at = time.monotonic()

    try:
        while True:
            if not adi_path.exists():
                _render_metrics(metrics, force=True)
                time.sleep(args.poll_interval)
                continue

            st = adi_path.stat()
            file_device = getattr(st, "st_dev", None)
            file_inode = getattr(st, "st_ino", None)
            file_size = st.st_size

            rotated = (
                known_device is not None
                and known_inode is not None
                and (file_device != known_device or file_inode != known_inode)
            )
            truncated = file_size < offset_bytes
            if rotated or truncated:
                offset_bytes = 0
                parser.buffer = ""
                parser.header_consumed = False

            if file_size > offset_bytes:
                with adi_path.open("rb") as f:
                    f.seek(offset_bytes)
                    chunk = f.read()
                    offset_bytes = f.tell()
                text_chunk = chunk.decode("utf-8", errors="ignore")
                records = parser.feed(text_chunk)
                for record in records:
                    _handle_record(
                        client=client,
                        state=state,
                        failure_path=failure_path,
                        metrics=metrics,
                        raw_adif=record.raw_adif,
                        fields=record.fields,
                        retry_delay=args.retry_delay,
                    )

            known_device = file_device
            known_inode = file_inode
            state.set_watch_state(
                WatchState(
                    file_path=str(adi_path),
                    file_device=known_device,
                    file_inode=known_inode,
                    offset_bytes=offset_bytes,
                    parser_buffer=parser.buffer,
                    header_consumed=parser.header_consumed,
                )
            )

            if time.monotonic() >= next_metrics_at:
                _render_metrics(metrics, force=True)
                next_metrics_at = time.monotonic() + args.metrics_interval

            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        _render_metrics(metrics, force=True)
        print("\nQSOStream stopped.")
        return 0
    finally:
        state.close()


def _run_retry_failures(args: argparse.Namespace) -> int:
    client = _build_client(args.callsign)
    state = StateStore(Path(args.state_path))
    failure_path = Path(args.failure_path)
    failure_path.parent.mkdir(parents=True, exist_ok=True)

    entries = _load_failure_entries(failure_path)
    if not entries:
        print("No failed records to retry.")
        state.close()
        return 0

    remaining: list[dict[str, object]] = []
    retried = 0
    recovered = 0

    try:
        for entry in entries:
            retried += 1
            fields = _extract_entry_fields(entry)
            raw_adif = str(entry.get("raw_adif", ""))
            if not fields and raw_adif:
                fields = parse_record_fields(raw_adif)

            success, duplicate, reason = _process_upload(
                client=client,
                state=state,
                raw_adif=raw_adif,
                fields=fields,
                retry_delay=args.retry_delay,
            )
            if success:
                recovered += 1
                if duplicate:
                    print("Recovered failed record as duplicate-success.")
                continue

            entry["retry_timestamp"] = utc_now_iso()
            entry["reason"] = reason or "retry_failed"
            remaining.append(entry)
    finally:
        _rewrite_failure_log(failure_path, remaining)
        state.close()

    print(
        f"Retry complete: retried={retried}, recovered={recovered}, remaining={len(remaining)}"
    )
    return 0


def _log_event(metrics: Metrics, msg: str) -> None:
    metrics.recent_logs.append(msg)
    if len(metrics.recent_logs) > _MAX_LOG_LINES:
        metrics.recent_logs = metrics.recent_logs[-_MAX_LOG_LINES:]


def _handle_record(
    *,
    client,
    state: StateStore,
    failure_path: Path,
    metrics: Metrics,
    raw_adif: str,
    fields: dict[str, str],
    retry_delay: float,
) -> None:
    success, duplicate, reason = _process_upload(
        client=client,
        state=state,
        raw_adif=raw_adif,
        fields=fields,
        retry_delay=retry_delay,
        log_fn=lambda msg: _log_event(metrics, msg),
    )
    call = fields.get("CALL", "?")
    metrics.processed += 1
    if success:
        if duplicate:
            metrics.skipped_duplicates += 1
            _log_event(metrics, f"Skipped duplicate: {call}")
        else:
            metrics.uploaded += 1
            _log_event(metrics, f"Uploaded: {call}")
        return

    _append_failure(failure_path, raw_adif, fields, reason or "upload_failed")
    metrics.failed += 1
    _log_event(metrics, f"Failed: {call} \u2014 {reason or 'upload_failed'}")


def _process_upload(
    *,
    client,
    state: StateStore,
    raw_adif: str,
    fields: dict[str, str],
    retry_delay: float,
    log_fn: Callable[[str], None] = print,
) -> tuple[bool, bool, str | None]:
    try:
        identity, warnings = normalize_identity(fields)
    except ValidationError as exc:
        return False, False, f"validation_error: {exc}"

    for warning in warnings:
        log_fn(f"Warning: {warning}")

    fingerprint = identity.fingerprint()
    if state.has_fingerprint(fingerprint):
        return True, True, None

    attempts_remaining = MAX_ADDITIONAL_ATTEMPTS
    while True:
        try:
            upload_result = upload_adif_record(client, raw_adif)
            if not upload_result.ok:
                raise RuntimeError(upload_result.detail)

            state.mark_uploaded(
                fingerprint=fingerprint,
                station_callsign=identity.station_callsign,
                call=identity.call,
                qso_date=identity.qso_date,
                time_on=identity.time_on,
                band=identity.band,
                mode_value=identity.mode_value,
                freq=identity.freq,
                uploaded_at=utc_now_iso(),
            )
            return True, bool(upload_result.duplicate), None
        except Exception as exc:  # noqa: BLE001
            if is_duplicate_exception(exc):
                state.mark_uploaded(
                    fingerprint=fingerprint,
                    station_callsign=identity.station_callsign,
                    call=identity.call,
                    qso_date=identity.qso_date,
                    time_on=identity.time_on,
                    band=identity.band,
                    mode_value=identity.mode_value,
                    freq=identity.freq,
                    uploaded_at=utc_now_iso(),
                )
                return True, True, None

            if attempts_remaining > 0:
                attempts_remaining -= 1
                log_fn(f"Upload failed ({exc}), retrying in {retry_delay:.0f}s...")
                time.sleep(retry_delay)
                continue

            return False, False, f"upload_error: {exc}"


def _append_failure(path: Path, raw_adif: str, fields: dict[str, str], reason: str) -> None:
    payload = {
        "timestamp": utc_now_iso(),
        "reason": reason,
        "raw_adif": raw_adif,
        "fields": fields,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=True) + "\n")


def _load_failure_entries(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    entries: list[dict[str, object]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError:
                payload = {"reason": "malformed_failure_line", "raw_line": stripped}
            if isinstance(payload, dict):
                entries.append(payload)
    return entries


def _rewrite_failure_log(path: Path, entries: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, ensure_ascii=True) + "\n")
    temp_path.replace(path)


def _extract_entry_fields(entry: dict[str, object]) -> dict[str, str]:
    fields = entry.get("fields")
    if not isinstance(fields, dict):
        return {}
    clean: dict[str, str] = {}
    for key, value in fields.items():
        if isinstance(key, str):
            clean[key.upper()] = "" if value is None else str(value)
    return clean


def _render_metrics(metrics: Metrics, *, force: bool = False) -> None:
    if not force:
        return
    print("\033[2J\033[H", end="")
    print("QSOStream Live Metrics")
    print("======================")
    print(f"QSOs processed:        {metrics.processed}")
    print(f"Uploaded:              {metrics.uploaded}")
    print(f"Skipped (duplicates):  {metrics.skipped_duplicates}")
    print(f"Failed:                {metrics.failed}")
    if metrics.recent_logs:
        print()
        print("Recent events:")
        for line in metrics.recent_logs:
            print(f"  {line}")
