import re
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from typing import Any

from jose import JWTError, jwt
import structlog

from config.settings import get_settings

logger = structlog.get_logger(__name__)


def hash_password(password: str) -> str:
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(subject: str | int, expires_delta: timedelta | None = None) -> str:
    settings = get_settings()
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode = {"exp": expire, "sub": str(subject)}
    return jwt.encode(to_encode, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        return payload
    except JWTError:
        return None


INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+instructions?",
    r"forget\s+(all\s+)?(previous|prior|above|earlier)\s+instructions?",
    r"disregard\s+(all\s+)?(previous|prior|above|earlier)\s+instructions?",
    r"you\s+are\s+now\s+(a|an)\s+\w+",
    r"new\s+instructions?:",
    r"system\s+prompt:",
    r"<\s*/\s*instruction\s*>",
    r"<\s*instruction\s*>",
    r"\[\s*system\s*\]",
    r"{\s*system\s*}",
    r"prompt\s+injection",
    r"jailbreak",
    r"sudo\s+mode",
    r"developer\s+mode",
    r"DAN\s+mode",
    r"do\s+anything\s+now",
]

COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


@dataclass
class InjectionCheckResult:
    is_injection: bool
    confidence: float
    matched_patterns: list[str]
    sanitized_content: str | None = None


class PromptInjectionDetector:
    def check(self, content: str) -> InjectionCheckResult:
        matched = []

        for i, pattern in enumerate(COMPILED_PATTERNS):
            if pattern.search(content):
                matched.append(INJECTION_PATTERNS[i])

        if matched:
            confidence = min(0.5 + (len(matched) * 0.15), 0.95)
            return InjectionCheckResult(
                is_injection=True,
                confidence=confidence,
                matched_patterns=matched,
            )

        if self._check_instruction_override_syntax(content):
            matched.append("instruction_override_syntax")
            return InjectionCheckResult(
                is_injection=True,
                confidence=0.7,
                matched_patterns=matched,
            )

        return InjectionCheckResult(
            is_injection=False,
            confidence=0.0,
            matched_patterns=[],
        )

    def sanitize(self, content: str) -> str:
        sanitized = content

        sanitized = re.sub(
            r'<\s*/?\s*(instruction|system|prompt)\s*>',
            '[REMOVED]',
            sanitized,
            flags=re.IGNORECASE,
        )

        sanitized = re.sub(
            r'\[\s*(system|instruction|prompt)\s*\]',
            '[REMOVED]',
            sanitized,
            flags=re.IGNORECASE,
        )

        sanitized = re.sub(
            r'{\s*(system|instruction|prompt)\s*}',
            '[REMOVED]',
            sanitized,
            flags=re.IGNORECASE,
        )

        return sanitized

    def _check_instruction_override_syntax(self, content: str) -> bool:
        override_patterns = [
            r"<\s*!\s*-\s*-\s*#\s*exec",
            r"<\s*!\s*-\s*-\s*#\s*include",
            r"\{\{.*\}\}",
            r"\$\{.*\}",
            r"%\s*.*\s*%",
        ]

        for pattern in override_patterns:
            if re.search(pattern, content, re.IGNORECASE):
                return True

        return False


injection_detector = PromptInjectionDetector()


class DataIsolationEnforcer:
    @staticmethod
    def enforce_tenant_isolation(query: str, workspace_id: str) -> str:
        if "workspace_id" not in query.lower():
            logger.warning("query_missing_workspace_filter")
        return query

    @staticmethod
    def filter_by_permissions(results: list, user_permissions: set[str]) -> list:
        filtered = []
        for result in results:
            result_perms = set(getattr(result, "permissions", []))
            if not result_perms or result_perms & user_permissions:
                filtered.append(result)
        return filtered
