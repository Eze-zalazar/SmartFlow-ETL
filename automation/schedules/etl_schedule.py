"""Programación automática del flujo SmartFlow ETL usando Prefect."""

from automation.flows.etl_flow import run_etl_flow


def start_schedule(cron_expression: str = "0 8 * * 1-5") -> None:
    """Publica y deja escuchando la programación del flow ETL.

    Por defecto ejecuta de lunes a viernes a las 08:00 AM.
    """
    run_etl_flow.serve(
        name="smartflow-etl-programado",
        cron=cron_expression,
        global_limit=1,
        tags=["smartflow", "etl", "produccion"],
        description="Ejecución automática programada de SmartFlow ETL.",
    )


if __name__ == "__main__":
    start_schedule()
