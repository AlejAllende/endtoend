---
name: sql-macro-analytics
description: Consultas analíticas en dialecto DuckDB usando CTEs, PIVOT/CASE y Window Functions financieras.
---
# Estándares de SQL Analítico (DuckDB)
1. Escribe SQL nativo de DuckDB.
2. Utiliza **CTEs (`WITH ... AS`)** y **Window Functions** (`LAG()`, `AVG() OVER (ORDER BY fecha ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)` para medias móviles de 7 días).
3. Implementa cálculos financieros clave directamente en SQL:
   - **Brecha Cambiaria (%):** `ROUND(((venta_blue - venta_oficial) / venta_oficial) * 100, 2)`.
   - **Variación Diaria (%)** usando `LAG(venta)`.
   - **Inflación Acumulada** usando producto logarítmico/exponencial o suma de variaciones mensuales.
4. Documenta cada consulta con la pregunta de negocio que responde.
