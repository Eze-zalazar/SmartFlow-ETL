"""Tareas de extracción de archivos CSV y Excel para SmartFlow ETL."""

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
from typing import Callable
from zipfile import BadZipFile

import pandas as pd

from config.settings import SUPPORTED_EXTENSIONS


@dataclass
class ExtractionResult:
    """Resultado de la extracción de múltiples archivos de entrada."""

    data: pd.DataFrame = field(default_factory=pd.DataFrame)
    processed_files: list[str] = field(default_factory=list)
    file_errors: list[dict[str, str]] = field(default_factory=list)
    file_hashes: dict[str, str] = field(default_factory=dict)
    skipped_files: list[str] = field(default_factory=list)


def compute_file_sha256(file_path: Path) -> str:
    """Calcula el hash SHA-256 de un archivo leyéndolo por bloques."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(file_path: Path) -> pd.DataFrame:
    """Lee un archivo CSV preservando los valores originales como texto."""
    try:
        return pd.read_csv(file_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(file_path, dtype=str, keep_default_na=False, encoding="latin-1")


def _read_excel(file_path: Path) -> pd.DataFrame:
    """Lee la primera hoja de un archivo Excel (.xlsx) como texto."""
    return pd.read_excel(file_path, engine="openpyxl", dtype=str, keep_default_na=False)


_READERS: dict[str, Callable[[Path], pd.DataFrame]] = {
    ".csv": _read_csv,
    ".xlsx": _read_excel,
}


def _prepare_dataframe(df: pd.DataFrame, file_path: Path) -> pd.DataFrame:
    """Normaliza encabezados y agrega metadatos de origen a cada fila."""
    prepared = df.copy()
    prepared.columns = [str(col).strip().lower() for col in prepared.columns]
    prepared["archivo_origen"] = file_path.name
    prepared["fila_origen"] = range(2, len(prepared) + 2)
    return prepared


def read_source_file(file_path: Path) -> pd.DataFrame:
    """Lee un archivo CSV o Excel individual y devuelve un DataFrame con metadatos."""
    extension = file_path.suffix.lower()
    reader = _READERS.get(extension)
    if reader is None:
        raise ValueError(f"Extensión no soportada: {extension}")

    df = reader(file_path)
    return _prepare_dataframe(df, file_path)


def extract_files(
    input_dir: Path,
    known_hashes: set[str] | None = None,
) -> ExtractionResult:
    """Lee todos los archivos CSV y Excel válidos dentro de una carpeta."""
    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"La carpeta de entrada no existe: {input_dir}")

    result = ExtractionResult()
    frames: list[pd.DataFrame] = []
    known = known_hashes or set()

    files = sorted(
        p for p in input_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )

    for file_path in files:
        file_hash = compute_file_sha256(file_path)
        if file_hash in known:
            result.skipped_files.append(file_path.name)
            continue

        try:
            df = read_source_file(file_path)
        except (pd.errors.EmptyDataError, pd.errors.ParserError, BadZipFile, ValueError, OSError) as exc:
            result.file_errors.append({"archivo": file_path.name, "error": str(exc)})
            continue

        result.processed_files.append(file_path.name)
        result.file_hashes[file_path.name] = file_hash
        if not df.empty:
            frames.append(df)

    if frames:
        result.data = pd.concat(frames, ignore_index=True)

    return result
