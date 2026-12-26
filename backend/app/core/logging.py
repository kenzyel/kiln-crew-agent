import logging
import re

SECRET_PATTERNS = (
    re.compile(r"(X-Kiln-Token[\"']?\s*[:=]\s*[\"']?)([^\s,;\"']+)", re.IGNORECASE),
    re.compile(r"(Authorization[\"']?\s*[:=]\s*[\"']?Bearer\s+)([^\s,;\"']+)", re.IGNORECASE),
    re.compile(r"(\bBearer\s+)([A-Za-z0-9._~+/=-]{8,})", re.IGNORECASE),
    re.compile(
        r"((?:api|secret|private)[_-]?key[\"']?\s*[:=]\s*[\"']?)([^\"'\s,;]+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"((?:access_token|client_secret|password)[\"']?\s*[:=]\s*[\"']?)([^\"'\s,;]+)",
        re.IGNORECASE,
    ),
    re.compile(r"()(\bsk-[A-Za-z0-9_-]{10,})"),
    re.compile(r"()(\b(?:ghp_|github_pat_|glpat-|hf_|xoxb-|AIza|AKIA)[A-Za-z0-9_-]{10,})"),
)


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]", redacted)
    return redacted


class SecretRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered)
        record.args = ()
        return True


def configure_logging() -> None:
    redactor = SecretRedactingFilter()
    root = logging.getLogger("kiln")
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s")
        )
        handler.addFilter(redactor)
        root.setLevel(logging.INFO)
        root.addHandler(handler)
    for name in (
        "uvicorn",
        "uvicorn.access",
        "uvicorn.error",
        "httpx",
        "httpcore",
        "litellm",
        "LiteLLM",
        "openai",
        "anthropic",
    ):
        lg = logging.getLogger(name)
        if not any(isinstance(f, SecretRedactingFilter) for f in lg.filters):
            lg.addFilter(redactor)


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
