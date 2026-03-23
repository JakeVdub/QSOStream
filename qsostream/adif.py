from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

_EOR_RE = re.compile(r"<eor>", re.IGNORECASE)
_EOH_RE = re.compile(r"<eoh>", re.IGNORECASE)
_SPEC_RE = re.compile(r"<([^:>]+):(\d+)(?::([^>]+))?>", re.IGNORECASE)


@dataclass
class ParsedRecord:
    raw_adif: str
    fields: dict[str, str]


class ADIStreamParser:
    def __init__(self, header_consumed: bool = False, buffer: str = "") -> None:
        self.header_consumed = header_consumed
        self.buffer = buffer

    def feed(self, chunk: str) -> list[ParsedRecord]:
        self.buffer += chunk
        records: list[ParsedRecord] = []

        if not self.header_consumed:
            if self.buffer.startswith("<"):
                self.header_consumed = True
            else:
                eoh_match = _EOH_RE.search(self.buffer)
                if not eoh_match:
                    return records
                self.buffer = self.buffer[eoh_match.end() :]
                self.header_consumed = True

        for record_text in self._consume_records():
            if not record_text.strip():
                continue
            fields = parse_record_fields(record_text)
            records.append(ParsedRecord(raw_adif=f"{record_text}<eor>", fields=fields))

        return records

    def _consume_records(self) -> Iterable[str]:
        start = 0
        for match in _EOR_RE.finditer(self.buffer):
            yield self.buffer[start : match.start()]
            start = match.end()
        self.buffer = self.buffer[start:]


def parse_record_fields(record_text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    pos = 0
    text_len = len(record_text)

    while pos < text_len:
        lt_index = record_text.find("<", pos)
        if lt_index < 0:
            break
        match = _SPEC_RE.match(record_text, lt_index)
        if not match:
            pos = lt_index + 1
            continue

        name = match.group(1).strip().upper()
        value_len = int(match.group(2))
        value_start = match.end()
        value_end = value_start + value_len
        value = record_text[value_start:value_end]
        fields[name] = value
        pos = value_end

    return fields
