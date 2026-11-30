"""Pipeline ETL para extraer indicadores macroeconómicos de Argentina y cargarlos en DuckDB."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd
import requests

BASE_URL = "https://api.argentinadatos.com/v1"
REQUEST_TIMEOUT = 15
START_DATE = "2024-01-01"
ALLOWED_DOLAR_CASAS = {"oficial", "blue", "bolsa", "contadoconliqui"}

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "macro_argentina.duckdb"


def fetch_json(endpoint: str) -> list[dict]:
    """Realiza una solicitud GET a la API con manejo de errores y timeout."""
    url = f"{BASE_URL}{endpoint}"
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.exceptions.Timeout as exc:
        raise RuntimeError(
            f"Tiempo de espera agotado al consultar la API: {url}"
        ) from exc
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "desconocido"
        raise RuntimeError(
            f"Error HTTP {status_code} al consultar la API: {url}"
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Error de red al consultar la API: {url}") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(f"La respuesta de la API no tiene formato JSON válido: {url}") from exc

    if not isinstance(data, list):
        raise RuntimeError(f"Formato inesperado en la respuesta de la API: {url}")
    return data


def normalize_date_column(df: pd.DataFrame, column: str = "fecha") -> pd.DataFrame:
    """Convierte una columna de fecha a tipo date y valida valores nulos."""
    if column not in df.columns:
        raise ValueError(f"Falta la columna requerida '{column}' en los datos recibidos.")
    df = df.copy()
    df[column] = pd.to_datetime(df[column], errors="coerce").dt.date
    df = df.dropna(subset=[column])
    return df


def extract_dolares() -> pd.DataFrame:
    """Extrae y limpia cotizaciones históricas de dólares."""
    print("Extrayendo cotizaciones de dólares...")
    raw_data = fetch_json("/cotizaciones/dolares")
    df = pd.DataFrame(raw_data)

    required_columns = {"casa", "compra", "venta", "fecha"}
    missing_columns = required_columns - set(df.columns)
    if missing_columns:
        raise ValueError(
            f"Faltan columnas en cotizaciones de dólares: {', '.join(sorted(missing_columns))}"
        )

    df = df[df["casa"].isin(ALLOWED_DOLAR_CASAS)].copy()
    df = normalize_date_column(df, "fecha")
    df = df[df["fecha"] >= pd.to_datetime(START_DATE).date()]

    df["compra"] = pd.to_numeric(df["compra"], errors="coerce")
    df["venta"] = pd.to_numeric(df["venta"], errors="coerce")
    df = df.dropna(subset=["compra", "venta"])

    df = df.drop_duplicates(subset=["fecha", "casa"])
    df = df.sort_values(["fecha", "casa"]).reset_index(drop=True)
    df = df[["fecha", "casa", "compra", "venta"]]

    print(f"Cotizaciones de dólares procesadas: {len(df):,} registros.")
    return df


def extract_inflacion() -> pd.DataFrame:
    """Extrae y limpia el índice mensual de inflación."""
    print("Extrayendo índice de inflación mensual...")
    raw_data = fetch_json("/finanzas/indices/inflacion")
    df = pd.DataFrame(raw_data)

    required_columns = {"fecha", "valor"}
    missing_columns = required_columns - set(df.columns)
    if missing_columns:
        raise ValueError(
            f"Faltan columnas en inflación: {', '.join(sorted(missing_columns))}"
        )

    df = normalize_date_column(df, "fecha")
    df = df[df["fecha"] >= pd.to_datetime(START_DATE).date()]
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna(subset=["valor"])

    df = df.drop_duplicates(subset=["fecha"])
    df = df.sort_values("fecha").reset_index(drop=True)
    df = df[["fecha", "valor"]]

    print(f"Registros de inflación procesados: {len(df):,} registros.")
    return df


def extract_riesgo_pais() -> pd.DataFrame:
    """Extrae y limpia el índice histórico de riesgo país."""
    print("Extrayendo índice de riesgo país...")
    raw_data = fetch_json("/finanzas/indices/riesgo-pais")
    df = pd.DataFrame(raw_data)

    required_columns = {"fecha", "valor"}
    missing_columns = required_columns - set(df.columns)
    if missing_columns:
        raise ValueError(
            f"Faltan columnas en riesgo país: {', '.join(sorted(missing_columns))}"
        )

    df = normalize_date_column(df, "fecha")
    df = df[df["fecha"] >= pd.to_datetime(START_DATE).date()]
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    df = df.dropna(subset=["valor"])

    df = df.drop_duplicates(subset=["fecha"])
    df = df.sort_values("fecha").reset_index(drop=True)
    df = df[["fecha", "valor"]]

    print(f"Registros de riesgo país procesados: {len(df):,} registros.")
    return df


def load_to_duckdb(
    dolares_df: pd.DataFrame,
    inflacion_df: pd.DataFrame,
    riesgo_pais_df: pd.DataFrame,
) -> None:
    """Carga los DataFrames en DuckDB de forma idempotente."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Cargando datos en DuckDB: {DB_PATH}")

    etl_metadata_df = pd.DataFrame(
        {
            "last_updated_utc": [datetime.now(timezone.utc).replace(microsecond=0)],
            "source_api": ["ArgentinaDatos"],
        }
    )

    with duckdb.connect(str(DB_PATH)) as conn:
        conn.register("dolares_df", dolares_df)
        conn.register("inflacion_df", inflacion_df)
        conn.register("riesgo_pais_df", riesgo_pais_df)
        conn.register("etl_metadata_df", etl_metadata_df)

        conn.execute("CREATE OR REPLACE TABLE fact_dolares AS SELECT * FROM dolares_df")
        conn.execute("CREATE OR REPLACE TABLE fact_inflacion AS SELECT * FROM inflacion_df")
        conn.execute("CREATE OR REPLACE TABLE fact_riesgo_pais AS SELECT * FROM riesgo_pais_df")
        conn.execute("CREATE OR REPLACE TABLE etl_metadata AS SELECT * FROM etl_metadata_df")

        counts = {
            "fact_dolares": conn.execute("SELECT COUNT(*) FROM fact_dolares").fetchone()[0],
            "fact_inflacion": conn.execute("SELECT COUNT(*) FROM fact_inflacion").fetchone()[0],
            "fact_riesgo_pais": conn.execute("SELECT COUNT(*) FROM fact_riesgo_pais").fetchone()[0],
        }

    print("Carga completada correctamente.")
    for table_name, row_count in counts.items():
        print(f"  - {table_name}: {row_count:,} filas")


def run_pipeline() -> None:
    """Ejecuta el pipeline ETL completo."""
    print("Iniciando pipeline ETL macroeconómico (ArgentinaDatos -> DuckDB)...")
    dolares_df = extract_dolares()
    inflacion_df = extract_inflacion()
    riesgo_pais_df = extract_riesgo_pais()
    load_to_duckdb(dolares_df, inflacion_df, riesgo_pais_df)
    print("Pipeline ETL finalizado con éxito.")


if __name__ == "__main__":
    try:
        run_pipeline()
    except Exception as exc:
        print(f"Error durante la ejecución del pipeline ETL: {exc}")
        raise
