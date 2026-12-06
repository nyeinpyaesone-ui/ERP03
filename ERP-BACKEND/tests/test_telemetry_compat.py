"""Regression guard for FastAPI 0.165.x and OpenTelemetry API 1.46.1."""

from opentelemetry import _logs


def test_fastapi_compat_get_logger_accepts_positional_optional_arguments():
    """FastAPI 0.165.0 passes the provider as the third positional argument."""
    logger = _logs.get_logger(
        "fastapi",
        "0.165.0",
        None,
        schema_url="https://opentelemetry.io/schemas/1.26.0",
    )

    assert logger is not None
