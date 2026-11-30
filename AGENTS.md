# Contexto y Estándares del Proyecto
- Proyecto de portafolio de **Data Analyst / Analytics Engineer** con datos reales de Argentina, almacenamiento en **DuckDB** y actualización automática vía **GitHub Actions**.
- Todo el texto visible al usuario (UI del dashboard, comentarios de negocio en SQL y README.md) debe estar en **español profesional**; nombres de tablas, columnas, variables y funciones en **inglés (snake_case)**.
- **Entorno Python:** Verifica si `python` está en el PATH; si no lo está, crea un entorno virtual `.venv` con el ejecutable de Python disponible en el sistema e instala las dependencias ahí.
- Genera `requirements.txt` únicamente con los nombres de los paquetes (`requests`, `pandas`, `duckdb`, `plotly`, `streamlit`) sin fijar versiones estrictas para asegurar despliegue limpio en Streamlit Cloud.
- Antes de finalizar, ejecuta `src/etl_pipeline.py` para poblar `data/macro_argentina.duckdb` con datos reales y verifica que `app.py` compile sin errores.
