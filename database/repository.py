"""Operaciones de persistencia, control de duplicados e historial en base de datos."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from database.models import (
    ArchivoIngestado,
    EjecucionETL,
    ErrorProcesamiento,
    VentaConsolidada,
)


@dataclass
class LoadSummary:
    """Resumen de carga de registros válidos en la base de datos."""

    inserted_count: int = 0
    skipped_duplicates: int = 0


def _utcnow_naive() -> datetime:
    """Devuelve la fecha y hora UTC actual sin zona horaria para compatibilidad SQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def start_execution(engine: Engine, archivos_procesados: int = 0, registros_totales: int = 0) -> int:
    """Registra el inicio de una ejecución ETL y devuelve su id_ejecucion."""
    with Session(engine) as session:
        with session.begin():
            ejecucion = EjecucionETL(
                fecha_inicio=_utcnow_naive(),
                estado="EN_PROCESO",
                archivos_procesados=archivos_procesados,
                registros_totales=registros_totales,
                registros_validos=0,
                registros_rechazados=0,
            )
            session.add(ejecucion)
            session.flush()
            return ejecucion.id_ejecucion


def finish_execution(
    engine: Engine,
    id_ejecucion: int,
    estado: str,
    archivos_procesados: int,
    registros_totales: int,
    registros_validos: int,
    registros_rechazados: int,
    mensaje: str | None = None,
) -> None:
    """Actualiza el estado final y las métricas de una ejecución ETL."""
    with Session(engine) as session:
        with session.begin():
            ejecucion = session.get(EjecucionETL, id_ejecucion)
            if ejecucion is None:
                raise ValueError(f"No se encontró la ejecución con id {id_ejecucion}")

            ejecucion.fecha_fin = _utcnow_naive()
            ejecucion.estado = estado
            ejecucion.archivos_procesados = archivos_procesados
            ejecucion.registros_totales = registros_totales
            ejecucion.registros_validos = registros_validos
            ejecucion.registros_rechazados = registros_rechazados
            ejecucion.mensaje = mensaje


def save_valid_sales(engine: Engine, id_ejecucion: int, df: pd.DataFrame) -> LoadSummary:
    """Inserta ventas válidas evitando duplicados por (codigo_operacion, sucursal)."""
    if df.empty:
        return LoadSummary()

    rows = df.to_dict(orient="records")
    codes = list({str(row["codigo_operacion"]) for row in rows})
    now = _utcnow_naive()

    with Session(engine) as session:
        with session.begin():
            existing_rows = session.execute(
                select(VentaConsolidada.codigo_operacion, VentaConsolidada.sucursal).where(
                    VentaConsolidada.codigo_operacion.in_(codes)
                )
            ).all()
            existing_keys = {(row[0], row[1]) for row in existing_rows}

            new_records: list[VentaConsolidada] = []
            skipped = 0

            for row in rows:
                key = (str(row["codigo_operacion"]), str(row["sucursal"]))
                if key in existing_keys:
                    skipped += 1
                    continue

                existing_keys.add(key)
                new_records.append(
                    VentaConsolidada(
                        id_ejecucion=id_ejecucion,
                        codigo_operacion=str(row["codigo_operacion"]),
                        sucursal=str(row["sucursal"]),
                        fecha=row["fecha"],
                        cliente=str(row["cliente"]),
                        producto=str(row["producto"]),
                        cantidad=int(row["cantidad"]),
                        precio_unitario=Decimal(str(row["precio_unitario"])),
                        total=Decimal(str(row["total"])),
                        archivo_origen=str(row["archivo_origen"]),
                        fecha_carga=now,
                    )
                )

            if new_records:
                session.add_all(new_records)

            return LoadSummary(
                inserted_count=len(new_records),
                skipped_duplicates=skipped,
            )


def save_processing_errors(
    engine: Engine,
    id_ejecucion: int,
    rejected_records: list[dict[str, Any]],
) -> int:
    """Guarda los registros rechazados en la tabla errores_procesamiento."""
    if not rejected_records:
        return 0

    now = _utcnow_naive()
    with Session(engine) as session:
        with session.begin():
            records = [
                ErrorProcesamiento(
                    id_ejecucion=id_ejecucion,
                    archivo_origen=str(err["archivo_origen"]),
                    fila_origen=int(err["fila_origen"]),
                    motivo_error=str(err["motivo_error"]),
                    datos_originales=str(err["datos_originales"]),
                    fecha_registro=now,
                )
                for err in rejected_records
            ]
            session.add_all(records)
            return len(records)


def get_execution_history(engine: Engine, limit: int = 20) -> list[EjecucionETL]:
    """Devuelve las últimas ejecuciones registradas ordenadas de la más reciente a la más antigua."""
    with Session(engine) as session:
        stmt = (
            select(EjecucionETL)
            .order_by(EjecucionETL.id_ejecucion.desc())
            .limit(limit)
        )
        return list(session.scalars(stmt).all())


def get_processed_hashes(engine: Engine, hashes: list[str]) -> set[str]:
    """Devuelve el subconjunto de hashes SHA-256 que ya fueron procesados previamente."""
    if not hashes:
        return set()

    with Session(engine) as session:
        stmt = select(ArchivoIngestado.hash_sha256).where(
            ArchivoIngestado.hash_sha256.in_(hashes)
        )
        return set(session.scalars(stmt).all())


def register_processed_files(
    engine: Engine,
    id_ejecucion: int,
    files_with_hashes: dict[str, str],
) -> int:
    """Registra los hashes SHA-256 de los archivos procesados en la ejecución."""
    if not files_with_hashes:
        return 0

    now = _utcnow_naive()
    with Session(engine) as session:
        with session.begin():
            existing = set(
                session.scalars(
                    select(ArchivoIngestado.hash_sha256).where(
                        ArchivoIngestado.hash_sha256.in_(list(files_with_hashes.values()))
                    )
                ).all()
            )
            new_entries = [
                ArchivoIngestado(
                    id_ejecucion=id_ejecucion,
                    nombre_archivo=name,
                    hash_sha256=file_hash,
                    fecha_proceso=now,
                )
                for name, file_hash in files_with_hashes.items()
                if file_hash not in existing
            ]
            if new_entries:
                session.add_all(new_entries)
            return len(new_entries)
