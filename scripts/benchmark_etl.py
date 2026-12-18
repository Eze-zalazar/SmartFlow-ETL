"""Script de benchmark para medir el rendimiento real de SmartFlow ETL con un dataset sintético."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import time

import pandas as pd
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_etl_flow
from database.connection import init_db
from database.models import ArchivoIngestado, EjecucionETL, ErrorProcesamiento, VentaConsolidada


def generate_synthetic_csv(output_path: Path, num_rows: int) -> None:
    """Genera un archivo CSV sintético con ~95% de filas válidas y ~5% inválidas."""
    rows = []
    branches = ("Norte", "Sur", "Centro", "Oeste")
    products = ("Teclado", "Mouse", "Monitor 24", "Auriculares", "Webcam HD")
    for idx in range(1, num_rows + 1):
        # Cada 20 filas generamos una inválida (cantidad=0) para ejercitar validación y errores
        qty = 0 if idx % 20 == 0 else (idx % 5) + 1
        rows.append(
            {
                "codigo_operacion": f"BENCH-{idx:06d}",
                "fecha": "2026-04-15",
                "sucursal": branches[idx % len(branches)],
                "cliente": f"Cliente Sintetico {idx % 50}",
                "producto": products[idx % len(products)],
                "cantidad": qty,
                "precio_unitario": 1000.0 + (idx % 10) * 250.0,
            }
        )
    pd.DataFrame(rows).to_csv(output_path, index=False, encoding="utf-8")


def run_benchmark(num_rows: int = 2000, use_sqlserver: bool = False) -> dict[str, float | int | str]:
    """Ejecuta el pipeline completo sobre un dataset sintético y mide filas por segundo."""
    with tempfile.TemporaryDirectory() as tmp_str:
        base = Path(tmp_str)
        input_dir = base / "input"
        processed_dir = base / "processed"
        reports_dir = base / "reports"
        errors_dir = base / "errors"
        failed_dir = base / "failed"
        input_dir.mkdir()

        csv_path = input_dir / f"synthetic_{num_rows}.csv"
        generate_synthetic_csv(csv_path, num_rows)

        engine = init_db() if use_sqlserver else init_db(create_engine("sqlite:///:memory:", future=True))
        target_label = "SQL Server 2022 (Docker)" if use_sqlserver else "SQLite (:memory:)"

        id_ejecucion = None
        start = time.perf_counter()
        try:
            summary = run_etl_flow(
                input_dir=input_dir,
                processed_dir=processed_dir,
                reports_dir=reports_dir,
                errors_dir=errors_dir,
                failed_dir=failed_dir,
                engine=engine,
                archive_files=True,
                notify_webhook=False,
            )
            elapsed = time.perf_counter() - start
            id_ejecucion = summary["id_ejecucion"]
            rows_per_sec = round(num_rows / elapsed, 2) if elapsed > 0 else 0.0
            return {
                "target": target_label,
                "rows": num_rows,
                "valid_rows": summary["registros_validos"],
                "rejected_rows": summary["registros_rechazados"],
                "elapsed_seconds": round(elapsed, 3),
                "rows_per_second": rows_per_sec,
            }
        finally:
            if use_sqlserver and id_ejecucion is not None:
                with Session(engine) as session:
                    with session.begin():
                        session.execute(
                            delete(VentaConsolidada).where(
                                VentaConsolidada.id_ejecucion == id_ejecucion
                            )
                        )
                        session.execute(
                            delete(ErrorProcesamiento).where(
                                ErrorProcesamiento.id_ejecucion == id_ejecucion
                            )
                        )
                        session.execute(
                            delete(ArchivoIngestado).where(
                                ArchivoIngestado.id_ejecucion == id_ejecucion
                            )
                        )
                        session.execute(
                            delete(EjecucionETL).where(EjecucionETL.id_ejecucion == id_ejecucion)
                        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark sintético de SmartFlow ETL")
    parser.add_argument("--rows", type=int, default=2000, help="Cantidad de filas sintéticas")
    parser.add_argument(
        "--sqlserver",
        action="store_true",
        help="Ejecuta contra SQL Server configurado en .env y limpia los datos de prueba al finalizar",
    )
    args = parser.parse_args()

    result = run_benchmark(num_rows=args.rows, use_sqlserver=args.sqlserver)
    print("=== Benchmark SmartFlow ETL (Dataset Sintético) ===")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
