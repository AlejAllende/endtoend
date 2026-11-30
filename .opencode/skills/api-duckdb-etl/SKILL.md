---
name: api-duckdb-etl
description: Extracción resiliente desde APIs REST, limpieza con Pandas y carga idempotente en DuckDB.
---
# Estándares de Ingesta API y DuckDB
1. **Resiliencia HTTP:** Usa `requests` con `timeout=15` y `raise_for_status()`. Maneja excepciones de red con mensajes claros en consola.
2. **Endpoints Reales (ArgentinaDatos API):**
   - Cotizaciones históricas de dólares: `https://api.argentinadatos.com/v1/cotizaciones/dolares` (filtra las casas `'oficial'`, `'blue'`, `'bolsa'` (MEP) y `'contadoconliqui'` (CCL), desde `2024-01-01` en adelante).
   - Inflación mensual: `https://api.argentinadatos.com/v1/finanzas/indices/inflacion` (desde `2024-01-01` en adelante).
   - Riesgo País histórico: `https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais` (desde `2024-01-01` en adelante).
3. **Limpieza y Normalización:**
   - Convierte las fechas a tipo `DATE` (`pd.to_datetime(...).dt.date`), elimina duplicados por clave natural (`fecha` + `casa` en dólares; `fecha` en índices) y ordena cronológicamente.
4. **Carga Idempotente en DuckDB:**
   - Crea o reemplaza las tablas `fact_dolares`, `fact_inflacion` y `fact_riesgo_pais` dentro de `data/macro_argentina.duckdb` usando `CREATE OR REPLACE TABLE ... AS SELECT * FROM df`, además de una tabla de auditoría `etl_metadata` con la fecha/hora exacta de la última actualización (`last_updated_utc`).
