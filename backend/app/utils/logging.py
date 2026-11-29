"""Centralized logging configuration."""

import logging
import sys


def configure_logging(level_name: str = "INFO") -> None:
    """Configure structured console logging for the backend."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            handler.setFormatter(formatter)

    # Quiet noisy third-party loggers unless warning+
    logging.getLogger("uvicorn.access").setLevel(level)

