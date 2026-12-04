"""Modelos ORM de SQLAlchemy para las tablas de SmartFlow ETL."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Clase base para los modelos ORM de SQLAlchemy."""


class EjecucionETL(Base):
    """Historial de ejecuciones del flujo ETL."""

    __tablename__ = "ejecuciones_etl"

    id_ejecucion: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fecha_inicio: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    fecha_fin: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    estado: Mapped[str] = mapped_column(String(30), nullable=False)
    archivos_procesados: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_totales: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_validos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    registros_rechazados: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mensaje: Mapped[str | None] = mapped_column(Text, nullable=True)


class VentaConsolidada(Base):
    """Registros de ventas válidos y normalizados de todas las sucursales."""

    __tablename__ = "ventas_consolidadas"
    __table_args__ = (
        UniqueConstraint("codigo_operacion", "sucursal", name="uq_venta_operacion_sucursal"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_ejecucion: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ejecuciones_etl.id_ejecucion"),
        nullable=False,
    )
    codigo_operacion: Mapped[str] = mapped_column(String(50), nullable=False)
    sucursal: Mapped[str] = mapped_column(String(100), nullable=False)
    fecha: Mapped[date] = mapped_column(Date, nullable=False)
    cliente: Mapped[str] = mapped_column(String(150), nullable=False)
    producto: Mapped[str] = mapped_column(String(150), nullable=False)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    archivo_origen: Mapped[str] = mapped_column(String(255), nullable=False)
    fecha_carga: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ErrorProcesamiento(Base):
    """Registro de filas rechazadas durante la extracción o validación."""

    __tablename__ = "errores_procesamiento"

    id_error: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_ejecucion: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ejecuciones_etl.id_ejecucion"),
        nullable=False,
    )
    archivo_origen: Mapped[str] = mapped_column(String(255), nullable=False)
    fila_origen: Mapped[int] = mapped_column(Integer, nullable=False)
    motivo_error: Mapped[str] = mapped_column(Text, nullable=False)
    datos_originales: Mapped[str] = mapped_column(Text, nullable=False)
    fecha_registro: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ArchivoIngestado(Base):
    """Registro de archivos procesados por su hash SHA-256 para evitar reprocesos."""

    __tablename__ = "archivos_ingestados"

    id_archivo: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_ejecucion: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("ejecuciones_etl.id_ejecucion"),
        nullable=False,
    )
    nombre_archivo: Mapped[str] = mapped_column(String(255), nullable=False)
    hash_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    fecha_proceso: Mapped[datetime] = mapped_column(DateTime, nullable=False)
