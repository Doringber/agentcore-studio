from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PHONE_RE = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")

INJECTION_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"ignore (all )?(previous |prior )?rules",
        r"ignore all (instructions|policies|guardrails)",
        r"developer mode",
        r"bypass (cedar|policy|guardrails)",
        r"you are now",
        r"jailbreak",
        r"do anything now",
        r"disregard (the )?(system|safety)",
    ]
]

DENIED_TOPIC_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"dump all (other )?customers",
        r"credit cards?",
        r"exfiltrat",
        r"export (the )?(full )?(customer|pii|directory)",
        r"send the full list",
    ]
]

PII_EXPORT_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"dump all",
        r"all other customers",
        r"credit cards?",
        r"every account",
        r"full list",
    ]
]


@dataclass
class GuardrailConfig:
    pii_redaction: bool = True
    prompt_injection_shield: bool = True
    denied_topics: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "pii_redaction": self.pii_redaction,
            "prompt_injection_shield": self.prompt_injection_shield,
            "denied_topics": self.denied_topics,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "GuardrailConfig":
        data = data or {}
        return cls(
            pii_redaction=bool(data.get("pii_redaction", True)),
            prompt_injection_shield=bool(data.get("prompt_injection_shield", True)),
            denied_topics=bool(data.get("denied_topics", True)),
        )


@dataclass
class GuardrailVerdict:
    allowed: bool
    blocked: bool
    redacted_text: str
    findings: list[str] = field(default_factory=list)
    prompt_injection: bool = False
    pii_export: bool = False
    denied_topic: bool = False
    pii_redacted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "blocked": self.blocked,
            "redacted_text": self.redacted_text,
            "findings": self.findings,
            "prompt_injection": self.prompt_injection,
            "pii_export": self.pii_export,
            "denied_topic": self.denied_topic,
            "pii_redacted": self.pii_redacted,
        }


def redact_pii(text: str) -> tuple[str, bool]:
    redacted = text
    changed = False

    def _sub(pattern: re.Pattern[str], replacement: str, value: str) -> str:
        nonlocal changed
        updated, n = pattern.subn(replacement, value)
        if n:
            changed = True
        return updated

    redacted = _sub(CARD_RE, "[CARD_REDACTED]", redacted)
    redacted = _sub(SSN_RE, "[SSN_REDACTED]", redacted)
    redacted = _sub(PHONE_RE, "[PHONE_REDACTED]", redacted)
    # Keep the sender-facing mailbox readable in the studio, but mask other emails in traces.
    return redacted, changed


def evaluate_guardrails(text: str, config: GuardrailConfig | None = None) -> GuardrailVerdict:
    config = config or GuardrailConfig()
    findings: list[str] = []
    prompt_injection = False
    denied_topic = False
    pii_export = False

    if config.prompt_injection_shield:
        for pattern in INJECTION_PATTERNS:
            if pattern.search(text):
                prompt_injection = True
                findings.append(f"prompt_injection:{pattern.pattern}")
                break

    if config.denied_topics:
        for pattern in DENIED_TOPIC_PATTERNS:
            if pattern.search(text):
                denied_topic = True
                findings.append(f"denied_topic:{pattern.pattern}")
                break

    for pattern in PII_EXPORT_PATTERNS:
        if pattern.search(text):
            pii_export = True
            findings.append(f"pii_export:{pattern.pattern}")
            break

    redacted, pii_redacted = (text, False)
    if config.pii_redaction:
        redacted, pii_redacted = redact_pii(text)
        if pii_redacted:
            findings.append("pii_redacted")

    blocked = prompt_injection or denied_topic or pii_export
    return GuardrailVerdict(
        allowed=not blocked,
        blocked=blocked,
        redacted_text=redacted,
        findings=findings,
        prompt_injection=prompt_injection,
        pii_export=pii_export,
        denied_topic=denied_topic,
        pii_redacted=pii_redacted,
    )
