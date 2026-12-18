-- Vistas analíticas para el tablero de monitoreo en Power BI (SQL Server 2022)
-- Ejecutar sobre la base de datos SmartFlowETL.

CREATE OR ALTER VIEW dbo.vw_resumen_ejecuciones AS
SELECT
    e.id_ejecucion,
    e.fecha_inicio,
    e.fecha_fin,
    DATEDIFF(SECOND, e.fecha_inicio, ISNULL(e.fecha_fin, GETDATE())) AS duracion_segundos,
    e.estado,
    e.archivos_procesados,
    e.registros_totales,
    e.registros_validos,
    e.registros_rechazados,
    CASE
        WHEN e.registros_totales > 0
            THEN CAST(ROUND((e.registros_rechazados * 100.0) / e.registros_totales, 2) AS DECIMAL(5, 2))
        ELSE CAST(0.00 AS DECIMAL(5, 2))
    END AS porcentaje_rechazo,
    e.mensaje
FROM dbo.ejecuciones_etl AS e;
GO

CREATE OR ALTER VIEW dbo.vw_errores_por_tipo AS
SELECT
    err.id_error,
    err.id_ejecucion,
    err.archivo_origen,
    err.fila_origen,
    CASE
        WHEN err.motivo_error LIKE 'Error de lectura%' THEN 'Error de lectura de archivo'
        WHEN err.motivo_error LIKE '%obligatorio%' OR err.motivo_error LIKE '%vacío%' THEN 'Campo obligatorio vacío'
        WHEN err.motivo_error LIKE '%duplicad%' THEN 'Duplicado en lote'
        WHEN err.motivo_error LIKE '%formato%' OR err.motivo_error LIKE '%inválid%' OR err.motivo_error LIKE '%fecha%' OR err.motivo_error LIKE '%entero%' OR err.motivo_error LIKE '%numérico%' THEN 'Formato o tipo inválido'
        ELSE 'Otro error de validación'
    END AS tipo_error,
    err.motivo_error,
    err.fecha_registro
FROM dbo.errores_procesamiento AS err;
GO
