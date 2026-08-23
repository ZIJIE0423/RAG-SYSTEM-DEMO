import re


PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PHONE", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    (
        "ID_CARD",
        re.compile(r"(?<!\d)\d{17}[0-9Xx](?!\d)"),
    ),
    (
        "EMAIL",
        re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    ),
    (
        "STUDENT_ID",
        re.compile(r"(?i)(?:(?:学号|student[ _-]?id)\s*[:：]?\s*)([A-Za-z]?\d{8,16})"),
    ),
)


def redact_pii(text: str) -> str:
    """Redact common identifiers while leaving course and teacher names intact."""
    redacted = text
    for pii_type, pattern in PII_PATTERNS:
        if pii_type == "STUDENT_ID":
            redacted = pattern.sub(f"学号[REDACTED_{pii_type}]", redacted)
        else:
            redacted = pattern.sub(f"[REDACTED_{pii_type}]", redacted)
    return redacted
