"""Exception types for the ZWDS ruleset and chart engine."""
from __future__ import annotations


class ZwdsError(RuntimeError):
    """Base error."""


class RuleNotFoundError(ZwdsError):
    pass


class RuleValidationError(ZwdsError):
    pass


class InputValidationError(ZwdsError):
    pass


class CalendarError(ZwdsError):
    pass


class ChartError(ZwdsError):
    pass
