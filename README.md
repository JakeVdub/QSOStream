# QSOStream

QSOStream tails an ADIF log file and uploads new QSO records to QRZ using `qrz-logbook-client`.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
qsostream watch --adi-path /path/to/wsjtx_log.adi --callsign KE9AKI
```

Retry previously failed uploads and compact the failure file:

```bash
qsostream retry-failures --callsign KE9AKI
```

## Configuration

- `QRZ_API_TOKEN`: QRZ API token (prompted if missing)
- User-Agent format: `QSOStream (CALLSIGN)`
- Default state DB: `state/qso_uploader.db`
- Default failure log: `state/failed_qsos.jsonl` (append-only)
