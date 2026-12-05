"""The error raised where a check refuses a document outright, with the TypeScript SDK's codes."""
from __future__ import annotations

from typing import List, Literal, Optional, Sequence

from .validate import Finding

ErrorCode = Literal["VALIDATION_FAILED", "BAD_REQUEST", "FORBIDDEN"]


class AwlError(Exception):
    """A refused document or request. ``code`` matches the TypeScript SDK's ``AwlError`` codes, and
    ``findings`` holds the failed checks for ``VALIDATION_FAILED``."""

    def __init__(self, code: ErrorCode, message: str, findings: Optional[Sequence[Finding]] = None) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message
        self.findings: List[Finding] = list(findings or [])

    def __repr__(self) -> str:
        return f"AwlError({self.code!r}, {self.message!r})"
