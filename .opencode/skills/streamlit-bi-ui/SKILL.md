---
name: streamlit-bi-ui
description: Dashboard macroeconómico conectado a DuckDB en modo oscuro con Plotly.
---
# Estándares de Visualización BI
1. Configura `st.set_page_config(..., layout="wide")` y usa `@st.cache_data(ttl=3600)` para consultar DuckDB en modo solo lectura (`duckdb.connect(..., read_only=True)`).
2. Muestra en la cabecera la **fecha de última actualización automática del pipeline** leída desde la tabla `etl_metadata`.
3. Barra lateral (`st.sidebar`) con selector de rango de fechas y selector de tipos de cambio (`oficial`, `blue`, `bolsa`, `contadoconliqui`).
4. Fila superior de 4 KPIs (`st.metric`) con valores reales más recientes y variación respecto al registro anterior (`delta`):
   - **Dólar Blue (Venta)**
   - **Brecha Cambiaria (Blue vs. Oficial %)**
   - **Riesgo País (puntos)**
   - **Última Inflación Mensual (%)**
5. Grilla 2x2 de gráficos interactivos en Plotly (`template="plotly_dark"`):
   - Evolución histórica comparativa de cotizaciones del Dólar (líneas múltiples).
   - Evolución de la Brecha Cambiaria (%) con área sombreada.
   - Evolución del Riesgo País con media móvil de 7 días calculada en SQL.
   - Inflación Mensual (%) en gráfico de barras con etiquetas de valor.
