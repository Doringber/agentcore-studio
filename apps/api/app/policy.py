from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import repo_root

TOKEN_RE = re.compile(
    r"""
    \s*(
        @[A-Za-z_][A-Za-z0-9_]*
      | "(?:\\.|[^"\\])*"
      | '(?:\\.|[^'\\])*'
      | -?\d+(?:\.\d+)?
      | ==|!=|<=|>=|&&|\|\||[(){}.,!<>=]
      | [A-Za-z_][A-Za-z0-9_:]*
    )
    """,
    re.VERBOSE,
)


@dataclass
class Policy:
    policy_id: str
    effect: str
    advice: str | None
    action: str | None
    condition: str | None
    source: str


@dataclass
class Decision:
    decision: str
    policy_id: str | None
    reason: str
    matched: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "policy_id": self.policy_id,
            "reason": self.reason,
            "matched": self.matched,
        }


class PolicyEngine:
    def __init__(self, source: str) -> None:
        self.source = source
        self.policies = parse_policies(source)

    def evaluate(self, action: str, context: dict[str, Any]) -> Decision:
        matched: list[str] = []
        forbids: list[Policy] = []
        permits: list[Policy] = []
        approvals: list[Policy] = []

        for policy in self.policies:
            if not _action_matches(policy.action, action):
                continue
            if policy.condition and not eval_condition(policy.condition, context):
                continue
            matched.append(policy.policy_id)
            if policy.effect == "forbid":
                forbids.append(policy)
            elif policy.advice == "require_approval":
                approvals.append(policy)
            else:
                permits.append(policy)

        if forbids:
            winner = forbids[0]
            return Decision(
                decision="DENY",
                policy_id=winner.policy_id,
                reason=f"Forbidden by {winner.policy_id}",
                matched=matched,
            )
        if approvals and not _approval_granted(context):
            winner = approvals[0]
            return Decision(
                decision="REQUIRE_APPROVAL",
                policy_id=winner.policy_id,
                reason=f"Human approval required by {winner.policy_id}",
                matched=matched,
            )
        if permits:
            winner = permits[0]
            return Decision(
                decision="ALLOW",
                policy_id=winner.policy_id,
                reason=f"Permitted by {winner.policy_id}",
                matched=matched,
            )
        return Decision(
            decision="DENY",
            policy_id=None,
            reason="Default deny: no matching permit",
            matched=matched,
        )


def load_default_policies() -> str:
    path = repo_root() / "agentcore" / "policies" / "studio.cedar"
    return path.read_text(encoding="utf-8")


def parse_policies(source: str) -> list[Policy]:
    policies: list[Policy] = []
    chunks = _split_policies(source)
    for chunk in chunks:
        policies.append(_parse_one(chunk))
    return policies


def _split_policies(source: str) -> list[str]:
    cleaned = re.sub(r"//.*?$", "", source, flags=re.M)
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for char in cleaned:
        buf.append(char)
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == ";" and depth == 0:
            text = "".join(buf).strip()
            if text:
                parts.append(text)
            buf = []
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_one(chunk: str) -> Policy:
    annotations = dict(re.findall(r'@([A-Za-z_][A-Za-z0-9_]*)\("([^"]*)"\)', chunk))
    body = re.sub(r'@[A-Za-z_][A-Za-z0-9_]*\("[^"]*"\)\s*', "", chunk).strip()
    effect_match = re.match(r"(permit|forbid)\s*\(", body, re.I)
    if not effect_match:
        raise ValueError(f"Unable to parse policy: {chunk[:80]}")
    effect = effect_match.group(1).lower()
    action = None
    action_match = re.search(
        r'action\s*==\s*(?:AgentCore::)?Action::"([^"]+)"',
        body,
    )
    if action_match:
        raw = action_match.group(1)
        action = raw.split("___")[-1]
    condition = None
    when_match = re.search(r"when\s*\{(.*)\}\s*;?\s*$", body, re.S)
    if when_match:
        condition = when_match.group(1).strip()
    policy_id = annotations.get("id") or f"{effect}_{len(body)}"
    return Policy(
        policy_id=policy_id,
        effect=effect,
        advice=annotations.get("advice"),
        action=action,
        condition=condition,
        source=chunk,
    )


def _action_matches(policy_action: str | None, requested: str) -> bool:
    if policy_action is None:
        return True
    return policy_action == requested or policy_action.endswith(requested)


def _approval_granted(context: dict[str, Any]) -> bool:
    approval = context.get("approval") or {}
    return bool(approval.get("granted"))


def eval_condition(expr: str, context: dict[str, Any]) -> bool:
    tokens = _tokenize(expr)
    parser = _CondParser(tokens, context)
    value = parser.parse_or()
    if parser.pos != len(tokens):
        raise ValueError(f"Unexpected token in condition: {tokens[parser.pos:]}")
    return bool(value)


def _tokenize(expr: str) -> list[str]:
    tokens = TOKEN_RE.findall(expr)
    compact = re.sub(r"\s+", "", expr)
    rebuilt = "".join(tokens)
    if rebuilt != compact:
        # Allow leftover whitespace-only mismatches by comparing without spaces.
        if rebuilt.replace(" ", "") != compact:
            raise ValueError(f"Unable to tokenize condition: {expr}")
    return tokens


class _CondParser:
    def __init__(self, tokens: list[str], context: dict[str, Any]) -> None:
        self.tokens = tokens
        self.context = context
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def eat(self, expected: str | None = None) -> str:
        token = self.peek()
        if token is None:
            raise ValueError("Unexpected end of condition")
        if expected and token != expected:
            raise ValueError(f"Expected {expected}, got {token}")
        self.pos += 1
        return token

    def parse_or(self) -> Any:
        value = self.parse_and()
        while self.peek() == "||":
            self.eat("||")
            rhs = self.parse_and()
            value = bool(value) or bool(rhs)
        return value

    def parse_and(self) -> Any:
        value = self.parse_unary()
        while self.peek() == "&&":
            self.eat("&&")
            rhs = self.parse_unary()
            value = bool(value) and bool(rhs)
        return value

    def parse_unary(self) -> Any:
        if self.peek() == "!":
            self.eat("!")
            return not bool(self.parse_unary())
        return self.parse_comparison()

    def parse_comparison(self) -> Any:
        left = self.parse_primary()
        op = self.peek()
        if op in {"==", "!=", "<", ">", "<=", ">="}:
            self.eat()
            right = self.parse_primary()
            return _compare(left, op, right)
        return left

    def parse_primary(self) -> Any:
        token = self.peek()
        if token is None:
            raise ValueError("Unexpected end of primary")
        if token == "(":
            self.eat("(")
            value = self.parse_or()
            self.eat(")")
            return value
        if token in {"true", "false"}:
            self.eat()
            return token == "true"
        if token[0] in {'"', "'"}:
            self.eat()
            return token[1:-1]
        if re.fullmatch(r"-?\d+(?:\.\d+)?", token):
            self.eat()
            return float(token) if "." in token else int(token)
        if token.startswith("context") or token[0].isalpha():
            return self.parse_path()
        raise ValueError(f"Unexpected token {token}")

    def parse_path(self) -> Any:
        parts = [self.eat()]
        while self.peek() == ".":
            self.eat(".")
            parts.append(self.eat())
        if self.peek() == "(":
            method = parts.pop()
            self.eat("(")
            arg = self.parse_or()
            self.eat(")")
            target = _resolve(self.context, parts)
            if method == "contains":
                if isinstance(target, (list, tuple, set, str)):
                    return arg in target
                return False
            raise ValueError(f"Unsupported method {method}")
        return _resolve(self.context, parts)


def _resolve(context: dict[str, Any], parts: list[str]) -> Any:
    current: Any = {"context": context}
    if parts[0] != "context":
        current = context
    else:
        parts = parts[1:]
        current = context
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _compare(left: Any, op: str, right: Any) -> bool:
    if op == "==":
        return left == right
    if op == "!=":
        return left != right
    if left is None or right is None:
        return False
    if op == "<":
        return left < right
    if op == ">":
        return left > right
    if op == "<=":
        return left <= right
    if op == ">=":
        return left >= right
    raise ValueError(op)


def policy_files() -> list[Path]:
    root = repo_root() / "agentcore" / "policies"
    return sorted(root.glob("*.cedar"))
