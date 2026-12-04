"""Pruebas unitarias para el módulo de extracción (Entregable 3)."""

from pathlib import Path

import pandas as pd
import pytest

from automation.tasks.extract import extract_files, read_source_file


def test_read_csv_file(tmp_path: Path) -> None:
    csv_path = tmp_path / "sucursal_norte.csv"
    csv_path.write_text(
        " Codigo_Operacion , Sucursal , Cantidad \n"
        "001,Norte,3\n"
        "002,Norte,5\n",
        encoding="utf-8",
    )

    df = read_source_file(csv_path)

    assert list(df.columns) == [
        "codigo_operacion",
        "sucursal",
        "cantidad",
        "archivo_origen",
        "fila_origen",
    ]
    assert df["codigo_operacion"].tolist() == ["001", "002"]
    assert df["archivo_origen"].tolist() == ["sucursal_norte.csv", "sucursal_norte.csv"]
    assert df["fila_origen"].tolist() == [2, 3]


def test_read_excel_file(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "sucursal_sur.xlsx"
    source_df = pd.DataFrame(
        {
            "Codigo_Operacion": ["101", "102"],
            "Sucursal": ["Sur", "Sur"],
            "Cantidad": [2, 4],
        }
    )
    source_df.to_excel(xlsx_path, index=False, engine="openpyxl")

    df = read_source_file(xlsx_path)

    assert df["codigo_operacion"].tolist() == ["101", "102"]
    assert df["archivo_origen"].tolist() == ["sucursal_sur.xlsx", "sucursal_sur.xlsx"]
    assert df["fila_origen"].tolist() == [2, 3]


def test_extract_multiple_files_and_ignore_unsupported(tmp_path: Path) -> None:
    (tmp_path / "ventas_norte.csv").write_text(
        "codigo_operacion,sucursal\n001,Norte\n",
        encoding="utf-8",
    )
    pd.DataFrame({"codigo_operacion": ["002"], "sucursal": ["Sur"]}).to_excel(
        tmp_path / "ventas_sur.xlsx",
        index=False,
        engine="openpyxl",
    )
    (tmp_path / "notas.txt").write_text("ignorar este archivo", encoding="utf-8")

    result = extract_files(tmp_path)

    assert result.processed_files == ["ventas_norte.csv", "ventas_sur.xlsx"]
    assert result.file_errors == []
    assert len(result.data) == 2
    assert result.data["sucursal"].tolist() == ["Norte", "Sur"]


def test_extract_corrupt_file_records_error_and_continues(tmp_path: Path) -> None:
    (tmp_path / "valido.csv").write_text(
        "codigo_operacion,sucursal\n001,Centro\n",
        encoding="utf-8",
    )
    (tmp_path / "corrupto.xlsx").write_text("no es un zip xlsx valido", encoding="utf-8")

    result = extract_files(tmp_path)

    assert result.processed_files == ["valido.csv"]
    assert len(result.file_errors) == 1
    assert result.file_errors[0]["archivo"] == "corrupto.xlsx"
    assert len(result.data) == 1


def test_extract_missing_directory_raises(tmp_path: Path) -> None:
    missing_dir = tmp_path / "no_existe"

    with pytest.raises(FileNotFoundError):
        extract_files(missing_dir)
