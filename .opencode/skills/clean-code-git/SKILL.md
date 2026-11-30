---
name: clean-code-git
description: Arquitectura del proyecto, manejo de DuckDB en Git y configuración de Streamlit Cloud.
---
# Estándares de Ingeniería y Estructura
1. Separa responsabilidades:
   - `src/etl_pipeline.py` para ingesta desde API y persistencia en DuckDB.
   - `data/macro_argentina.duckdb` como almacenamiento analítico embebido.
   - `sql/macro_queries.sql` con consultas analíticas puras.
   - `.github/workflows/update_pipeline.yml` para ejecución programada diaria.
   - `app.py` en la raíz únicamente para lectura desde DuckDB y visualización.
2. Configura `.gitignore` ignorando `.venv/`, `__pycache__/`, `.env`, `.DS_Store`, pero **asegurándote de trackear `data/macro_argentina.duckdb`** para que Streamlit Cloud lea la base actualizada sin servidores externos.
3. Utiliza `pathlib.Path` para todas las rutas de archivos.
