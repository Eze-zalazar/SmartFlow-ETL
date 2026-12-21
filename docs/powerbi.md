# Tablero de Monitoreo y Ventas en Power BI

Esta guía describe cómo conectar **Power BI Desktop** a SQL Server (`SmartFlowETL`) para visualizar el estado operativo de las automatizaciones ETL junto con las ventas consolidadas.

---

## 1. Crear las vistas analíticas en SQL Server

Antes de conectar Power BI, ejecutá [database/views.sql](../database/views.sql) sobre la base `SmartFlowETL` (desde Azure Data Studio, SSMS o Python/Docker). Esto crea dos vistas idempotentes:

- `dbo.vw_resumen_ejecuciones`: agrega `duracion_segundos` y `porcentaje_rechazo` por ejecución.
- `dbo.vw_errores_por_tipo`: clasifica cada fila de `errores_procesamiento` en `tipo_error` (`Campo obligatorio vacío`, `Formato o tipo inválido`, `Duplicado en lote`, `Error de lectura de archivo`, `Otro error de validación`).

---

## 2. Conexión desde Power BI Desktop

1. Abrí **Power BI Desktop** → **Obtener datos** → **SQL Server**.
2. **Servidor:** `localhost,1433`
3. **Base de datos:** `SmartFlowETL`
4. **Modo de conectividad:** `Importar` (o `DirectQuery` para monitoreo en tiempo real).
5. Seleccioná:
   - `dbo.vw_resumen_ejecuciones`
   - `dbo.vw_errores_por_tipo`
   - `dbo.ventas_consolidadas`
   - `dbo.archivos_ingestados`

---

## 3. Medidas DAX recomendadas

```dax
Total Ejecuciones = COUNTROWS(vw_resumen_ejecuciones)

Tasa Exito % =
DIVIDE(
    CALCULATE(COUNTROWS(vw_resumen_ejecuciones), vw_resumen_ejecuciones[estado] = "EXITOSO"),
    [Total Ejecuciones],
    0
)

Duracion Promedio (s) = AVERAGE(vw_resumen_ejecuciones[duracion_segundos])

Filas Validacion Total = SUM(vw_resumen_ejecuciones[registros_totales])

Filas Validas = SUM(vw_resumen_ejecuciones[registros_validos])

Filas Rechazadas = SUM(vw_resumen_ejecuciones[registros_rechazados])

Tasa Rechazo % = DIVIDE([Filas Rechazadas], [Filas Validacion Total], 0)

Ventas Consolidadas $ = SUM(ventas_consolidadas[total])
```

---

## 4. Diseño sugerido del tablero (2 páginas)

### Página 1 — Estado de Automatizaciones (Operativa)
- **Tarjetas KPI superiores:** `Total Ejecuciones`, `Tasa Exito %`, `Duracion Promedio (s)`, `Filas Validas`, `Filas Rechazadas`.
- **Gráfico de columnas apiladas:** `Filas Validas` vs `Filas Rechazadas` por `fecha_inicio` / `id_ejecucion`.
- **Gráfico de barras horizontales:** recuento de errores por `tipo_error` (`vw_errores_por_tipo`).
- **Gráfico de líneas:** evolución de `duracion_segundos` por corrida.
- **Tabla de detalle:** `id_ejecucion`, `fecha_inicio`, `estado`, `archivos_procesados`, `porcentaje_rechazo`, `mensaje`.

### Página 2 — Consolidado de Ventas (Negocio)
- **Tarjetas KPI:** `Ventas Consolidadas $`, cantidad de operaciones únicas, ticket promedio.
- **Gráficos:** ventas por `sucursal`, top productos por facturación y evolución diaria por `fecha`.

---

## 5. Capturas del tablero

Una vez armado tu archivo `.pbix` en Power BI Desktop, guardá las capturas en `docs/images/` (por ejemplo `docs/images/powerbi_automatizaciones.png`) y referencialas aquí para mostrarlas en tu portfolio.
