"""Local-only technical logging, separate from the workbook report."""

import logging
import platform
import sys
import traceback
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

from param_dxf import __version__

_LOG = logging.getLogger(__name__)


class _RecentLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: deque[str] = deque(maxlen=150)

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))

    def snapshot(self) -> str:
        self.acquire()
        try:
            return "\n".join(self.lines)
        finally:
            self.release()


class Diagnostics:
    def __init__(self, directory: Path, *, debug: bool = False) -> None:
        log = logging.getLogger("param_dxf")
        log.setLevel(logging.DEBUG if debug else logging.INFO)
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.recent = _RecentLog()
        self.recent.setFormatter(formatter)
        log.addHandler(self.recent)
        self.file: Path | None = None
        try:
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / "param-dxf.log"
            handler = RotatingFileHandler(
                path, maxBytes=512_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(formatter)
            log.addHandler(handler)
            self.file = path
        except OSError:
            _LOG.warning(
                "Could not open log file; retaining recent diagnostics in memory"
            )
        _LOG.info(
            "param-dxf %s | %s %s %s | Python %s | packaged=%s",
            __version__,
            platform.system(),
            platform.release(),
            platform.machine(),
            platform.python_version(),
            getattr(sys, "frozen", False),
        )

    def text(self) -> str:
        return self.recent.snapshot()


def log_failure(stage: str, exc: BaseException) -> None:
    # No exception text or source lines: validation/third-party errors may echo cell values.
    frames = traceback.extract_tb(exc.__traceback__)
    stack = "\n".join(
        f"  {Path(frame.filename).name}:{frame.lineno} in {frame.name}"
        for frame in frames
    )
    _LOG.error("%s: %s\n%s", stage, type(exc).__name__, stack)
