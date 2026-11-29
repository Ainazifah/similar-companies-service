import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

MYT = timezone(timedelta(hours=8))
REG_RE = re.compile(r"^SYN-\d{6}$")
MAX_DESCRIPTION_CHARS = 500


@dataclass
class CompanyUpsert:
    registration_no: str
    updated_at: datetime | None
    company_name: str | None
    nature_of_business: str | None
    state: str | None
    industry: str | None


@dataclass
class StatusChange:
    registration_no: str
    updated_at: datetime | None


@dataclass
class Rejected:
    reason: str


def normalize_reg(value) -> str | None:
    if not isinstance(value, str):
        return None
    reg = value.strip().upper()
    return reg if REG_RE.match(reg) else None


def parse_timestamp(value) -> datetime | None:
    """Return a UTC datetime, or None if missing or unreadable."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.strip())
            if dt.tzinfo is None:  # assumption: no timezone means Malaysia time
                dt = dt.replace(tzinfo=MYT)
            return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return None


def clean_text(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def collapse_repeats(text: str) -> str:
    """'A B A B A B' -> 'A B'. Fixes descriptions repeated many times."""
    words = text.split()
    for size in range(1, len(words) // 2 + 1):
        if len(words) % size == 0 and words == words[:size] * (len(words) // size):
            return " ".join(words[:size])
    return text


def clean_description(value) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    return collapse_repeats(text)[:MAX_DESCRIPTION_CHARS]


def clean_state(value) -> str | None:
    text = clean_text(value)
    return text.title() if text else None


def parse_event(body: bytes) -> CompanyUpsert | StatusChange | Rejected:
    try:
        event = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return Rejected("invalid JSON")
    if not isinstance(event, dict):
        return Rejected("message is not a JSON object")

    reg = normalize_reg(event.get("registrationNumber"))
    if reg is None:
        return Rejected("missing or invalid registrationNumber")

    updated_at = parse_timestamp(event.get("updatedAt"))
    kind = event.get("type")

    if kind == "company-struck-off":
        return StatusChange(reg, updated_at)
    if kind != "company-upserted":
        return Rejected(f"unknown event type: {kind!r}")

    data = event.get("data")
    if not isinstance(data, dict):
        return Rejected("missing or invalid data")

    return CompanyUpsert(
        registration_no=reg,
        updated_at=updated_at,
        company_name=clean_text(data.get("companyName")),
        nature_of_business=clean_description(data.get("natureOfBusiness")),
        state=clean_state(data.get("state")),
        industry=clean_text(data.get("industry")),
    )