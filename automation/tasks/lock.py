"""Control de concurrencia mediante archivo de bloqueo atómico."""

from contextlib import contextmanager
import os
from pathlib import Path
from typing import Iterator


class ExecutionLockError(RuntimeError):
    """Se lanza cuando ya existe otra ejecución de SmartFlow ETL en curso."""


@contextmanager
def etl_execution_lock(lock_path: Path) -> Iterator[None]:
    """Adquiere un bloqueo exclusivo en disco y lo libera al finalizar."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ExecutionLockError(
            f"Ya hay otra ejecución de SmartFlow ETL en curso (lock: {lock_path.name})."
        ) from exc

    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
    finally:
        os.close(fd)

    try:
        yield
    finally:
        lock_path.unlink(missing_ok=True)
