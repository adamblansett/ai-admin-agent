import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class RedactionResult:
    """Output of a PII redaction pass with reversible token mapping."""

    redacted_text: str
    redaction_count: int
    redacted_types: list[str] = field(default_factory=list)
    token_map: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class MultiRedactionResult:
    """Output of a coordinated multi-text PII redaction pass sharing token IDs."""

    redacted_texts: list[str]
    redaction_count: int
    redacted_types: list[str] = field(default_factory=list)
    token_map: dict[str, str] = field(default_factory=dict)


class PiiRedactor:
    """Scrubs sensitive PII entities before outbound cloud LLM transmission."""

    _SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
    _LABELED_ID_PATTERN = re.compile(
        r"(?i)\b(?:passport\s*(?:#|no\.?|number)?\s*[:#-]?\s*[A-Z0-9-]{5,}|"
        r"dob\s*[:=]\s*[0-9/\-A-Za-z]+)"
    )
    _CARD_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
    _EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _PHONE_PATTERN = re.compile(
        r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}(?!\w)"
    )

    def redact(self, text: str) -> RedactionResult:
        """Replace PII spans with numbered tokens and track types detected."""
        multi = self.redact_many([text])
        return RedactionResult(
            redacted_text=multi.redacted_texts[0],
            redaction_count=multi.redaction_count,
            redacted_types=multi.redacted_types,
            token_map=multi.token_map,
        )

    def redact_many(self, texts: list[str]) -> MultiRedactionResult:
        """Redact multiple texts under one shared token namespace to prevent collisions."""
        token_map: dict[str, str] = {}
        reverse_map: dict[str, str] = {}
        counters: dict[str, int] = {}
        detected_types: list[str] = []

        def _register_type(pii_type: str) -> None:
            if pii_type not in detected_types:
                detected_types.append(pii_type)

        def _replace(match_text: str, pii_type: str) -> str:
            if match_text in reverse_map:
                return reverse_map[match_text]
            counters[pii_type] = counters.get(pii_type, 0) + 1
            token = f"[REDACTED_{pii_type}_{counters[pii_type]}]"
            token_map[token] = match_text
            reverse_map[match_text] = token
            _register_type(pii_type)
            return token

        def _card_sub(match: re.Match[str]) -> str:
            raw = match.group(0)
            digits = "".join(ch for ch in raw if ch.isdigit())
            if 13 <= len(digits) <= 16:
                return _replace(raw, "CARD")
            return raw

        redacted_texts: list[str] = []
        for text in texts:
            if not text:
                redacted_texts.append(text)
                continue
            working = self._SSN_PATTERN.sub(lambda m: _replace(m.group(0), "SSN"), text)
            working = self._LABELED_ID_PATTERN.sub(lambda m: _replace(m.group(0), "ID"), working)
            working = self._CARD_PATTERN.sub(_card_sub, working)
            working = self._EMAIL_PATTERN.sub(lambda m: _replace(m.group(0), "EMAIL"), working)
            working = self._PHONE_PATTERN.sub(lambda m: _replace(m.group(0), "PHONE"), working)
            redacted_texts.append(working)

        return MultiRedactionResult(
            redacted_texts=redacted_texts,
            redaction_count=len(token_map),
            redacted_types=detected_types,
            token_map=token_map,
        )

    @staticmethod
    def restore(text: str, token_map: dict[str, str]) -> str:
        """Restore redacted tokens in local post-processing using token_map."""
        restored = text
        for token, original in token_map.items():
            restored = restored.replace(token, original)
        return restored
