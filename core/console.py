"""Small, dependency-free console logging helpers for Gearworks."""

import logging
import os
import sys
from typing import Optional, TextIO


RESET = "\x1b[0m"
DIM = "\x1b[2m"
CYAN = "\x1b[36m"
LEVEL_COLORS = {
    logging.DEBUG: "\x1b[90m",
    logging.INFO: "\x1b[36m",
    logging.WARNING: "\x1b[33m",
    logging.ERROR: "\x1b[31m",
    logging.CRITICAL: "\x1b[1;31m",
    25: "\x1b[32m",  # SUCCESS
}

SUCCESS = 25
logging.addLevelName(SUCCESS, "SUCCESS")


def _color_is_enabled(stream: TextIO) -> bool:
    """Enable ANSI colors for interactive terminals, with standard opt-outs."""
    if "NO_COLOR" in os.environ:
        return False

    force_color = os.environ.get("FORCE_COLOR")
    if force_color is not None:
        return force_color.strip().lower() not in {"", "0", "false", "no"}

    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError):
        return False


class ConsoleFormatter(logging.Formatter):
    """Compact timestamped formatter with optional ANSI color accents."""

    def __init__(
        self, color_enabled: Optional[bool] = None, stream: Optional[TextIO] = None
    ):
        super().__init__(datefmt="%H:%M:%S")
        self.color_enabled = color_enabled
        self.stream = stream or sys.stderr

    def format(self, record: logging.LogRecord) -> str:
        timestamp = self.formatTime(record, self.datefmt)
        level = f"{record.levelname:<8}"
        name = record.name.rsplit(".", 1)[-1].upper()
        message = record.getMessage()

        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"
        if record.stack_info:
            message = f"{message}\n{self.formatStack(record.stack_info)}"

        color_enabled = self.color_enabled
        if color_enabled is None:
            color_enabled = _color_is_enabled(self.stream)

        if color_enabled:
            color = LEVEL_COLORS.get(record.levelno, CYAN)
            timestamp = f"{DIM}{timestamp}{RESET}"
            level = f"{color}{level}{RESET}"
            name = f"{CYAN}{name:<10}{RESET}"
        else:
            name = f"{name:<10}"

        return f"{timestamp} {level} {name} {message}"


def _configured_level() -> int:
    requested = os.environ.get("GEARWORKS_LOG_LEVEL", "INFO").strip().upper()
    level = logging.getLevelName(requested)
    return level if isinstance(level, int) else logging.INFO


def configure_logging(
    level: Optional[int] = None,
    stream: Optional[TextIO] = None,
    color_enabled: Optional[bool] = None,
) -> logging.Handler:
    """Configure the root logger once, without adding third-party packages."""
    root = logging.getLogger()
    handler = next(
        (item for item in root.handlers
         if getattr(item, "_gearworks_console_handler", False)),
        None,
    )

    if handler is None:
        handler = logging.StreamHandler(stream or sys.stderr)
        handler._gearworks_console_handler = True
        root.addHandler(handler)
    elif stream is not None:
        handler.setStream(stream)

    handler.setFormatter(
        ConsoleFormatter(color_enabled=color_enabled, stream=stream or sys.stderr)
    )
    root.setLevel(_configured_level() if level is None else level)
    return handler


def log_success(logger: logging.Logger, message: str, *args, **kwargs) -> None:
    """Emit a successful lifecycle milestone in green."""
    logger.log(SUCCESS, message, *args, **kwargs)


def get_logger(component: str) -> logging.Logger:
    """Return a logger under the application's namespace."""
    if component.startswith("gearworks"):
        name = component
    else:
        name = f"gearworks.{component}"
    return logging.getLogger(name)
