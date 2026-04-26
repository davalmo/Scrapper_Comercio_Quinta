"""Logging central. Cada modulo llama a `get_logger(__name__)`.

- Consola: nivel INFO o superior.
- Archivo `logs/<modulo>.log`: nivel DEBUG (todo). Rota a 2 MB, 5 backups.
- Hay tambien un `logs/quinta.log` que junta todo lo del proyecto.
"""
import logging
import logging.handlers
from pathlib import Path

LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 2_000_000
BACKUP_COUNT = 5

_formatter = logging.Formatter(LOG_FORMAT, DATE_FORMAT)


def _shared_file_handler() -> logging.Handler:
    handler = logging.handlers.RotatingFileHandler(
        LOG_DIR / "quinta.log",
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(_formatter)
    return handler


_shared_handler_singleton = None


def _get_shared_handler() -> logging.Handler:
    global _shared_handler_singleton
    if _shared_handler_singleton is None:
        _shared_handler_singleton = _shared_file_handler()
    return _shared_handler_singleton


def get_logger(name: str, filename: str | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(_formatter)
    logger.addHandler(console)

    short = (filename or name.split(".")[-1]) + ".log"
    own_file = logging.handlers.RotatingFileHandler(
        LOG_DIR / short,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    own_file.setLevel(logging.DEBUG)
    own_file.setFormatter(_formatter)
    logger.addHandler(own_file)

    logger.addHandler(_get_shared_handler())

    return logger
