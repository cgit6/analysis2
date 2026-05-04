from __future__ import annotations


class AnalysisConfigurationError(ValueError):
    """Raised when analysis rules or configuration are missing or invalid."""


class AnalysisDataError(ValueError):
    """Raised when input data is missing required facts for declared capabilities."""
