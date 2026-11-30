"""Dashboard macroeconómico de Argentina conectado a DuckDB."""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from purchasing_power import (  # noqa: E402
    SIMULATION_CASAS,
    calculate_final_real_value,
    calculate_optimal_coverage,
    calculate_return_pct,
    normalize_date,
    simulate_dollar_rotation,
    simulate_purchasing_power,
    validate_period,
)

DB_PATH = PROJECT_ROOT / "data" / "macro_argentina.duckdb"
SQL_PATH = PROJECT_ROOT / "sql" / "macro_queries.sql"
DOLAR_CASAS = ["oficial", "blue", "bolsa", "contadoconliqui"]
NAV_PANEL = "Panel macroeconómico"
NAV_PURCHASING_POWER = "Simulador de poder adquisitivo"
NAV_ROTATION = "Simulador de rotación entre dólares"
NAV_SQL = "Consultas SQL"
NAV_OPTIONS = (NAV_PANEL, NAV_PURCHASING_POWER, NAV_ROTATION, NAV_SQL)
CASA_LABELS = {
    "oficial": "Oficial",
    "blue": "Blue",
    "bolsa": "Bolsa (MEP)",
    "contadoconliqui": "Contado con Liquidación (CCL)",
}


st.set_page_config(
    page_title="Panel Macroeconómico Argentina",
    page_icon="📊",
    layout="wide",
)


@st.cache_data(ttl=3600)
def run_query(query: str, params: list | None = None) -> pd.DataFrame:
    """Ejecuta una consulta SQL en DuckDB en modo solo lectura."""
    with duckdb.connect(str(DB_PATH), read_only=True) as conn:
        if params is None:
            return conn.execute(query).df()
        return conn.execute(query, params).df()


@st.cache_data(ttl=3600)
def load_sql_file(path_str: str) -> str:
    """Lee el archivo de consultas SQL para mostrarlo en el dashboard."""
    return Path(path_str).read_text(encoding="utf-8")


def get_last_update() -> str:
    """Obtiene la fecha de última actualización del pipeline ETL."""
    query = """
        SELECT CAST(last_updated_utc AS VARCHAR) AS last_updated_utc
        FROM etl_metadata
        ORDER BY last_updated_utc DESC
        LIMIT 1
    """
    df = run_query(query)
    if df.empty:
        return "No disponible"
    return str(df.loc[0, "last_updated_utc"])


def get_date_bounds() -> tuple[pd.Timestamp, pd.Timestamp]:
    """Obtiene el rango de fechas disponible en la base de datos."""
    query = """
        SELECT
            MIN(fecha) AS min_date,
            MAX(fecha) AS max_date
        FROM (
            SELECT fecha FROM fact_dolares
            UNION ALL
            SELECT fecha FROM fact_inflacion
            UNION ALL
            SELECT fecha FROM fact_riesgo_pais
        ) all_dates
    """
    df = run_query(query)
    min_date = pd.to_datetime(df.loc[0, "min_date"])
    max_date = pd.to_datetime(df.loc[0, "max_date"])
    return min_date, max_date


@st.cache_data(ttl=3600)
def get_dolar_date_bounds() -> tuple[pd.Timestamp, pd.Timestamp]:
    """Obtiene el rango de fechas con cotizaciones de dólar disponibles."""
    query = """
        SELECT
            MIN(fecha) AS min_date,
            MAX(fecha) AS max_date
        FROM fact_dolares
        WHERE casa IN (?, ?, ?, ?)
          AND compra IS NOT NULL
          AND venta IS NOT NULL
    """
    df = run_query(query, list(SIMULATION_CASAS))
    return pd.to_datetime(df.loc[0, "min_date"]), pd.to_datetime(df.loc[0, "max_date"])


@st.cache_data(ttl=3600)
def load_simulation_data(start, end) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Carga cotizaciones e inflación dentro del rango solicitado para los simuladores."""
    dolares_query = """
        SELECT fecha, casa, compra, venta
        FROM fact_dolares
        WHERE casa IN (?, ?, ?, ?)
          AND fecha BETWEEN ? AND ?
          AND compra IS NOT NULL
          AND venta IS NOT NULL
        ORDER BY fecha, casa
    """
    inflacion_query = """
        SELECT fecha, valor
        FROM fact_inflacion
        WHERE fecha BETWEEN ? AND ?
          AND valor IS NOT NULL
        ORDER BY fecha
    """
    dolares_df = run_query(dolares_query, [*SIMULATION_CASAS, start, end])
    inflacion_df = run_query(inflacion_query, [start, end])
    return dolares_df, inflacion_df


def get_kpis() -> dict:
    """Calcula los KPIs principales con su variación respecto al registro anterior."""
    blue_query = """
        SELECT fecha, venta
        FROM fact_dolares
        WHERE casa = 'blue'
        ORDER BY fecha DESC
        LIMIT 2
    """
    gap_query = """
        WITH daily_quotes AS (
            SELECT
                fecha,
                MAX(CASE WHEN casa = 'oficial' THEN venta END) AS venta_oficial,
                MAX(CASE WHEN casa = 'blue' THEN venta END) AS venta_blue
            FROM fact_dolares
            WHERE casa IN ('oficial', 'blue')
            GROUP BY fecha
        ),
        gap AS (
            SELECT
                fecha,
                ROUND(((venta_blue - venta_oficial) / NULLIF(venta_oficial, 0)) * 100, 2) AS brecha_cambiaria_pct
            FROM daily_quotes
            WHERE venta_oficial IS NOT NULL AND venta_blue IS NOT NULL
        )
        SELECT fecha, brecha_cambiaria_pct
        FROM gap
        ORDER BY fecha DESC
        LIMIT 2
    """
    risk_query = """
        SELECT fecha, valor
        FROM fact_riesgo_pais
        ORDER BY fecha DESC
        LIMIT 2
    """
    inflation_query = """
        SELECT fecha, valor
        FROM fact_inflacion
        ORDER BY fecha DESC
        LIMIT 2
    """

    blue_df = run_query(blue_query)
    gap_df = run_query(gap_query)
    risk_df = run_query(risk_query)
    inflation_df = run_query(inflation_query)

    def extract_metric(df: pd.DataFrame, column: str) -> tuple[float | None, float | None]:
        if df.empty:
            return None, None
        current_value = float(df.loc[0, column])
        previous_value = float(df.loc[1, column]) if len(df) > 1 else None
        delta_value = current_value - previous_value if previous_value is not None else None
        return current_value, delta_value

    blue_value, blue_delta = extract_metric(blue_df, "venta")
    gap_value, gap_delta = extract_metric(gap_df, "brecha_cambiaria_pct")
    risk_value, risk_delta = extract_metric(risk_df, "valor")
    inflation_value, inflation_delta = extract_metric(inflation_df, "valor")

    return {
        "blue_value": blue_value,
        "blue_delta": blue_delta,
        "gap_value": gap_value,
        "gap_delta": gap_delta,
        "risk_value": risk_value,
        "risk_delta": risk_delta,
        "inflation_value": inflation_value,
        "inflation_delta": inflation_delta,
    }


def format_currency(value: float | None) -> str:
    """Formatea valores monetarios en pesos argentinos."""
    if value is None:
        return "N/D"
    return f"$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_number(value: float | None, decimals: int = 2, suffix: str = "") -> str:
    """Formatea números con separadores locales."""
    if value is None:
        return "N/D"
    formatted = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted}{suffix}"


def format_delta(value: float | None, decimals: int = 2, suffix: str = "") -> str | None:
    """Formatea el delta para st.metric."""
    if value is None:
        return None
    formatted = f"{value:+,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted}{suffix}"


def format_effective_date(effective_date, is_exact: bool) -> str:
    """Formatea la fecha efectiva de cotización e indica si fue ajustada."""
    if effective_date is None:
        return "Sin dato"
    suffix = "" if is_exact else " (ajustada)"
    return f"{effective_date.isoformat()}{suffix}"


def format_casa_label(casa: str) -> str:
    """Devuelve la etiqueta visible de un tipo de cambio."""
    return CASA_LABELS.get(casa, casa)


def render_inflation_detail(inflation_factor: float, used_inflation_dates: list) -> None:
    """Muestra el detalle de las observaciones mensuales aplicadas al ajuste."""
    with st.expander("Detalle del ajuste por inflación"):
        if used_inflation_dates:
            first_date = used_inflation_dates[0]
            last_date = used_inflation_dates[-1]
            st.write(
                f"Se aplicaron {len(used_inflation_dates)} observaciones mensuales completas "
                f"entre {first_date} y {last_date}. Factor acumulado: {inflation_factor:.6f}."
            )
            st.write("Fechas utilizadas: " + ", ".join(item.isoformat() for item in used_inflation_dates))
        else:
            st.write(
                "No hay observaciones mensuales completas dentro del período seleccionado. "
                "El factor de inflación aplicado es 1,000000."
            )


def render_optimal_coverage_calculator(initial_amount: float, alternatives) -> None:
    """Muestra la calculadora de cobertura usando los resultados ya calculados."""
    st.subheader("Calculadora de cobertura óptima")
    st.markdown(
        "Definí qué porcentaje del ahorro se mantiene en pesos y cuánto se convierte al dólar "
        "elegido, aprovechando los resultados del simulador anterior."
    )
    st.caption(
        "El valor real de la combinación es lineal entre ambas alternativas, por lo que el máximo "
        "suele ubicarse en 0% o 100% de cobertura. El barrido permite visualizar el punto de "
        "indiferencia y comparar la mejor cobertura de cada dólar."
    )

    selector_col, step_col = st.columns([2, 1])
    with selector_col:
        selected_casa = st.selectbox(
            "Dólar para la cobertura",
            options=SIMULATION_CASAS,
            index=1,
            format_func=format_casa_label,
            key="coverage_casa",
        )
    with step_col:
        coverage_step = st.slider(
            "Paso del barrido (%)",
            min_value=1,
            max_value=25,
            value=5,
            step=1,
            key="coverage_step",
        )

    coverage_analysis = calculate_optimal_coverage(
        initial_amount, alternatives, float(coverage_step)
    )
    if coverage_analysis.best_overall is None:
        st.warning("No hay dólares con resultados válidos para calcular la cobertura óptima.")
        return

    best_overall = coverage_analysis.best_overall
    st.success(
        f"**Cobertura óptima global:** {best_overall.coverage_pct:.0f}% en "
        f"{format_casa_label(best_overall.casa)} y "
        f"{100 - best_overall.coverage_pct:.0f}% en pesos. Valor real final: "
        f"{format_currency(best_overall.final_real_value)}; rendimiento real: "
        f"{format_number(best_overall.real_return_pct, 2, ' %')}."
    )

    best_rows = []
    for casa, scenario in coverage_analysis.best_by_casa.items():
        if scenario is None:
            best_rows.append(
                {
                    "Dólar": format_casa_label(casa),
                    "Cobertura óptima": "Sin datos",
                    "Pesos sin cubrir": "Sin datos",
                    "Valor nominal final": "N/D",
                    "Valor real final": "N/D",
                    "Rendimiento real": "N/D",
                }
            )
            continue
        best_rows.append(
            {
                "Dólar": format_casa_label(casa),
                "Cobertura óptima": format_number(scenario.coverage_pct, 0, " %"),
                "Pesos sin cubrir": format_number(100 - scenario.coverage_pct, 0, " %"),
                "Valor nominal final": format_currency(scenario.final_nominal_value),
                "Valor real final": format_currency(scenario.final_real_value),
                "Rendimiento real": format_number(scenario.real_return_pct, 2, " %"),
            }
        )
    st.dataframe(pd.DataFrame(best_rows), use_container_width=True, hide_index=True)

    selected_scenarios = coverage_analysis.scenarios_by_casa.get(selected_casa, [])
    if not selected_scenarios:
        st.warning(
            f"No hay resultados válidos para calcular la cobertura con "
            f"{format_casa_label(selected_casa)} en el período seleccionado."
        )
        return

    coverage_df = pd.DataFrame(
        {
            "Cobertura (%)": [scenario.coverage_pct for scenario in selected_scenarios],
            "Valor real final (ARS)": [
                scenario.final_real_value for scenario in selected_scenarios
            ],
            "Valor nominal final (ARS)": [
                scenario.final_nominal_value for scenario in selected_scenarios
            ],
        }
    )

    fig_coverage = go.Figure()
    fig_coverage.add_trace(
        go.Scatter(
            x=coverage_df["Cobertura (%)"],
            y=coverage_df["Valor real final (ARS)"],
            mode="lines+markers",
            name="Valor real final",
            line=dict(color="#34D399", width=3),
        )
    )
    fig_coverage.add_trace(
        go.Scatter(
            x=coverage_df["Cobertura (%)"],
            y=coverage_df["Valor nominal final (ARS)"],
            mode="lines",
            name="Valor nominal final",
            line=dict(color="#60A5FA", width=2, dash="dash"),
        )
    )
    best_selected = coverage_analysis.best_by_casa.get(selected_casa)
    if best_selected is not None:
        fig_coverage.add_vline(
            x=best_selected.coverage_pct,
            line_dash="dash",
            line_color="#F59E0B",
            annotation_text=f"Óptimo {best_selected.coverage_pct:.0f}%",
            annotation_position="top left",
        )
    fig_coverage.update_layout(
        template="plotly_dark",
        xaxis_title="Cobertura en dólar (%)",
        yaxis_title="Valor final (ARS)",
        legend_title_text="Medida",
        hovermode="x unified",
    )
    st.plotly_chart(fig_coverage, use_container_width=True)


def render_purchasing_power_simulator() -> None:
    """Muestra el simulador de poder adquisitivo con controles y resultados."""
    st.header("Simulador de poder adquisitivo")
    st.markdown(
        "Compará cómo habría evolucionado un ahorro inicial en pesos si se mantenía en efectivo "
        "o se convertía al dólar oficial, blue, MEP o CCL."
    )
    st.warning(
        "Esta es una simulación histórica y no constituye asesoramiento financiero. "
        "No contempla comisiones, impuestos ni otros costos de operación."
    )

    simulation_min_date, simulation_max_date = get_dolar_date_bounds()
    amount_col, start_col, end_col = st.columns(3)
    with amount_col:
        initial_amount = st.number_input(
            "Monto inicial (ARS)",
            min_value=1.0,
            value=1_000_000.0,
            step=100_000.0,
            format="%.2f",
        )
    with start_col:
        simulation_start_date = st.date_input(
            "Fecha inicial",
            value=simulation_min_date.date(),
            min_value=simulation_min_date.date(),
            max_value=simulation_max_date.date(),
        )
    with end_col:
        simulation_end_date = st.date_input(
            "Fecha final",
            value=simulation_max_date.date(),
            min_value=simulation_min_date.date(),
            max_value=simulation_max_date.date(),
        )

    st.caption(
        "Regla de cotizaciones: se buscan cotizaciones dentro del rango seleccionado. Si no existe "
        "un dato exacto para la fecha elegida, se usa la última cotización disponible anterior; "
        "no se interpola ni se inventa un valor."
    )
    st.caption(
        "Regla de inflación: cada registro mensual representa un mes completo que finaliza en `fecha`. "
        "Se aplican solo observaciones posteriores a la fecha inicial y anteriores o iguales a la final, "
        "por lo que los meses parciales en los extremos quedan excluidos. El ajuste usa el producto "
        "compuesto de (1 + inflación mensual / 100)."
    )

    period_error = validate_period(simulation_start_date, simulation_end_date)
    if period_error:
        st.error(period_error)
        return

    start = normalize_date(simulation_start_date)
    end = normalize_date(simulation_end_date)

    simulation_dolares_df, simulation_inflacion_df = load_simulation_data(start, end)

    if simulation_dolares_df.empty:
        st.error("No hay cotizaciones de dólar disponibles en el rango seleccionado.")
        return

    alternatives, inflation_factor, used_inflation_dates = simulate_purchasing_power(
        initial_amount,
        start,
        end,
        simulation_dolares_df,
        simulation_inflacion_df,
    )

    render_inflation_detail(inflation_factor, used_inflation_dates)

    available_alternatives = [
        alternative
        for alternative in alternatives
        if alternative.available and alternative.final_real_value is not None
    ]
    if available_alternatives:
        best_alternative = max(
            available_alternatives,
            key=lambda alternative: alternative.final_real_value,
        )
        best_label = (
            best_alternative.label
            if best_alternative.name == "mantener_pesos"
            else CASA_LABELS.get(best_alternative.name, best_alternative.name)
        )
        st.success(
            f"**Mayor poder adquisitivo real:** {best_label}, con un valor real final de "
            f"{format_currency(best_alternative.final_real_value)} y un rendimiento real de "
            f"{format_number(best_alternative.real_return_pct, 2, ' %')}."
        )
    else:
        st.error("No hay alternativas con datos suficientes para comparar.")

    summary_rows = []
    for alternative in alternatives:
        label = (
            alternative.label
            if alternative.name == "mantener_pesos"
            else CASA_LABELS.get(alternative.name, alternative.name)
        )
        summary_rows.append(
            {
                "Alternativa": label,
                "Dólares obtenidos": (
                    format_number(alternative.units_bought, 4)
                    if alternative.units_bought is not None
                    else "N/D"
                ),
                "Valor nominal final": format_currency(alternative.final_nominal_value),
                "Valor real final": format_currency(alternative.final_real_value),
                "Rendimiento nominal": format_number(alternative.nominal_return_pct, 2, " %"),
                "Rendimiento real": format_number(alternative.real_return_pct, 2, " %"),
                "Compra efectiva": format_effective_date(
                    alternative.effective_buy_date, alternative.buy_exact
                ),
                "Venta efectiva": format_effective_date(
                    alternative.effective_sell_date, alternative.sell_exact
                ),
                "Detalle": alternative.message,
            }
        )

    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

    labels = [row["Alternativa"] for row in summary_rows]
    nominal_values = [
        float(alternative.final_nominal_value)
        if alternative.final_nominal_value is not None
        else None
        for alternative in alternatives
    ]
    real_values = [
        float(alternative.final_real_value)
        if alternative.final_real_value is not None
        else None
        for alternative in alternatives
    ]

    fig_comparison = go.Figure()
    fig_comparison.add_trace(
        go.Bar(
            name="Valor nominal final (ARS)",
            x=labels,
            y=nominal_values,
            marker_color="#60A5FA",
            text=[format_currency(value) if value is not None else "Sin datos" for value in nominal_values],
            textposition="outside",
        )
    )
    fig_comparison.add_trace(
        go.Bar(
            name="Valor real final (ARS)",
            x=labels,
            y=real_values,
            marker_color="#34D399",
            text=[format_currency(value) if value is not None else "Sin datos" for value in real_values],
            textposition="outside",
        )
    )
    fig_comparison.update_layout(
        template="plotly_dark",
        barmode="group",
        xaxis_title="Alternativa",
        yaxis_title="Valor final (ARS)",
        legend_title_text="Medida",
        hovermode="x unified",
    )
    st.plotly_chart(fig_comparison, use_container_width=True)
    render_optimal_coverage_calculator(initial_amount, alternatives)


def render_dollar_rotation_simulator() -> None:
    """Muestra el simulador de rotación entre tipos de dólar."""
    st.header("Simulador de rotación entre dólares")
    st.markdown(
        "Comprá un tipo de dólar en la fecha inicial y vendé otro en la fecha final. "
        "La grilla compara las 16 combinaciones posibles entre dólar oficial, blue, MEP y CCL."
    )
    st.warning(
        "Esta es una simulación histórica y no constituye asesoramiento financiero. "
        "No contempla comisiones, impuestos, spreads adicionales ni otros costos de operación."
    )

    simulation_min_date, simulation_max_date = get_dolar_date_bounds()
    amount_col, start_col, end_col = st.columns(3)
    with amount_col:
        rotation_initial_amount = st.number_input(
            "Monto inicial para rotación (ARS)",
            min_value=1.0,
            value=1_000_000.0,
            step=100_000.0,
            format="%.2f",
            key="rotation_initial_amount",
        )
    with start_col:
        rotation_start_date = st.date_input(
            "Fecha inicial de rotación",
            value=simulation_min_date.date(),
            min_value=simulation_min_date.date(),
            max_value=simulation_max_date.date(),
            key="rotation_start_date",
        )
    with end_col:
        rotation_end_date = st.date_input(
            "Fecha final de rotación",
            value=simulation_max_date.date(),
            min_value=simulation_min_date.date(),
            max_value=simulation_max_date.date(),
            key="rotation_end_date",
        )

    st.caption(
        "Se compra con la cotización `venta` del dólar de origen en la fecha inicial y se vende "
        "con la cotización `compra` del dólar de destino en la fecha final. "
        "Las cotizaciones se buscan solo dentro del rango elegido; si no hay dato exacto, se usa "
        "la última cotización disponible anterior. No se interpolan ni inventan valores."
    )
    st.caption(
        "El ajuste real aplica el mismo producto compuesto de inflación mensual que el simulador "
        "anterior. Las fechas efectivas de cada combinación se detallan en la tabla de resultados."
    )

    period_error = validate_period(rotation_start_date, rotation_end_date)
    if period_error:
        st.error(period_error)
        return

    start = normalize_date(rotation_start_date)
    end = normalize_date(rotation_end_date)
    rotation_dolares_df, rotation_inflacion_df = load_simulation_data(start, end)

    if rotation_dolares_df.empty:
        st.error("No hay cotizaciones de dólar disponibles en el rango seleccionado.")
        return

    rotation_results, inflation_factor, used_inflation_dates = simulate_dollar_rotation(
        rotation_initial_amount,
        start,
        end,
        rotation_dolares_df,
        rotation_inflacion_df,
    )
    render_inflation_detail(inflation_factor, used_inflation_dates)

    baseline_real_value = calculate_final_real_value(
        rotation_initial_amount, float(rotation_initial_amount), inflation_factor
    )
    baseline_real_return = calculate_return_pct(rotation_initial_amount, baseline_real_value)
    st.info(
        f"**Referencia — mantener pesos:** valor real final de "
        f"{format_currency(baseline_real_value)} y rendimiento real de "
        f"{format_number(baseline_real_return, 2, ' %')}."
    )

    available_results = [
        result
        for result in rotation_results
        if result.available and result.final_real_value is not None
    ]
    if available_results:
        best_result = max(available_results, key=lambda result: result.final_real_value)
        st.success(
            f"**Mejor combinación por poder adquisitivo real:** comprar "
            f"{format_casa_label(best_result.buy_casa)} y vender "
            f"{format_casa_label(best_result.sell_casa)}. Valor real final: "
            f"{format_currency(best_result.final_real_value)}; rendimiento real: "
            f"{format_number(best_result.real_return_pct, 2, ' %')}."
        )
    else:
        st.error("No hay combinaciones con datos suficientes para comparar.")

    summary_rows = []
    for result in rotation_results:
        summary_rows.append(
            {
                "Compra": format_casa_label(result.buy_casa),
                "Venta": format_casa_label(result.sell_casa),
                "Dólares obtenidos": (
                    format_number(result.units_bought, 4)
                    if result.units_bought is not None
                    else "N/D"
                ),
                "Valor nominal final": format_currency(result.final_nominal_value),
                "Valor real final": format_currency(result.final_real_value),
                "Rendimiento nominal": format_number(result.nominal_return_pct, 2, " %"),
                "Rendimiento real": format_number(result.real_return_pct, 2, " %"),
                "Compra efectiva": format_effective_date(
                    result.effective_buy_date, result.buy_exact
                ),
                "Venta efectiva": format_effective_date(
                    result.effective_sell_date, result.sell_exact
                ),
                "Detalle": result.message,
            }
        )

    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

    short_labels = {
        "oficial": "Oficial",
        "blue": "Blue",
        "bolsa": "MEP",
        "contadoconliqui": "CCL",
    }
    x_labels = [short_labels[casa] for casa in SIMULATION_CASAS]
    y_labels = [short_labels[casa] for casa in SIMULATION_CASAS]
    result_lookup = {(result.buy_casa, result.sell_casa): result for result in rotation_results}

    z_values = []
    text_values = []
    custom_values = []
    for buy_casa in SIMULATION_CASAS:
        z_row = []
        text_row = []
        custom_row = []
        for sell_casa in SIMULATION_CASAS:
            result = result_lookup[(buy_casa, sell_casa)]
            real_return = (
                result.real_return_pct
                if result.available and result.real_return_pct is not None
                else None
            )
            z_row.append(real_return)
            text_row.append(format_number(real_return, 2, " %"))
            custom_row.append(result.message)
        z_values.append(z_row)
        text_values.append(text_row)
        custom_values.append(custom_row)

    fig_rotation = go.Figure(
        data=go.Heatmap(
            z=z_values,
            x=x_labels,
            y=y_labels,
            text=text_values,
            texttemplate="%{text}",
            customdata=custom_values,
            colorscale="RdYlGn",
            zmid=0,
            colorbar=dict(title="Real %"),
            hovertemplate=(
                "Comprar %{y}<br>Vender %{x}<br>Rendimiento real: %{text}"
                "<br>%{customdata}<extra></extra>"
            ),
        )
    )
    fig_rotation.update_layout(
        template="plotly_dark",
        xaxis_title="Dólar de venta",
        yaxis_title="Dólar de compra",
        height=520,
    )
    fig_rotation.update_yaxes(autorange="reversed")
    st.plotly_chart(fig_rotation, use_container_width=True)
    st.caption(
        "La diagonal representa comprar y vender el mismo tipo de dólar; permite observar el "
        "impacto de la diferencia entre la cotización de venta y la de compra (spread implícito)."
    )


def render_macro_dashboard(start_date, end_date, selected_casas) -> None:
    """Muestra los KPIs y las visualizaciones del panel macroeconómico."""
    kpis = get_kpis()

    kpi_cols = st.columns(4)
    with kpi_cols[0]:
        st.metric(
            label="Dólar Blue (Venta)",
            value=format_currency(kpis["blue_value"]),
            delta=format_delta(kpis["blue_delta"], decimals=2),
        )
    with kpi_cols[1]:
        st.metric(
            label="Brecha Cambiaria (Blue vs. Oficial %)",
            value=format_number(kpis["gap_value"], decimals=2, suffix=" %"),
            delta=format_delta(kpis["gap_delta"], decimals=2, suffix=" p.p."),
        )
    with kpi_cols[2]:
        st.metric(
            label="Riesgo País (puntos)",
            value=format_number(kpis["risk_value"], decimals=0),
            delta=format_delta(kpis["risk_delta"], decimals=0),
            delta_color="inverse",
        )
    with kpi_cols[3]:
        st.metric(
            label="Última Inflación Mensual (%)",
            value=format_number(kpis["inflation_value"], decimals=2, suffix=" %"),
            delta=format_delta(kpis["inflation_delta"], decimals=2, suffix=" p.p."),
            delta_color="inverse",
        )

    if selected_casas:
        placeholders = ", ".join(["?"] * len(selected_casas))
        dolares_query = f"""
            SELECT fecha, casa, compra, venta
            FROM fact_dolares
            WHERE casa IN ({placeholders})
              AND fecha BETWEEN ? AND ?
            ORDER BY fecha, casa
        """
        dolares_params = [*selected_casas, start_date, end_date]
        dolares_df = run_query(dolares_query, dolares_params)
    else:
        dolares_df = pd.DataFrame()

    if not dolares_df.empty:
        dolares_df["fecha"] = pd.to_datetime(dolares_df["fecha"])
        dolares_df["tipo_cambio"] = dolares_df["casa"].map(CASA_LABELS).fillna(dolares_df["casa"])

    gap_query = """
        WITH daily_quotes AS (
            SELECT
                fecha,
                MAX(CASE WHEN casa = 'oficial' THEN venta END) AS venta_oficial,
                MAX(CASE WHEN casa = 'blue' THEN venta END) AS venta_blue
            FROM fact_dolares
            WHERE fecha BETWEEN ? AND ?
            GROUP BY fecha
        )
        SELECT
            fecha,
            ROUND(((venta_blue - venta_oficial) / NULLIF(venta_oficial, 0)) * 100, 2) AS brecha_cambiaria_pct
        FROM daily_quotes
        WHERE venta_oficial IS NOT NULL AND venta_blue IS NOT NULL
        ORDER BY fecha
    """
    gap_df = run_query(gap_query, [start_date, end_date])
    if not gap_df.empty:
        gap_df["fecha"] = pd.to_datetime(gap_df["fecha"])

    risk_query = """
        WITH riesgo_base AS (
            SELECT
                fecha,
                valor AS riesgo_pais
            FROM fact_riesgo_pais
            WHERE fecha BETWEEN ? AND ?
        )
        SELECT
            fecha,
            riesgo_pais,
            ROUND(
                AVG(riesgo_pais) OVER (
                    ORDER BY fecha
                    ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                ),
                2
            ) AS riesgo_pais_media_movil_7d
        FROM riesgo_base
        ORDER BY fecha
    """
    risk_df = run_query(risk_query, [start_date, end_date])
    if not risk_df.empty:
        risk_df["fecha"] = pd.to_datetime(risk_df["fecha"])

    inflation_query = """
        SELECT
            fecha,
            valor AS inflacion_mensual_pct
        FROM fact_inflacion
        WHERE fecha BETWEEN ? AND ?
        ORDER BY fecha
    """
    inflation_df = run_query(inflation_query, [start_date, end_date])
    if not inflation_df.empty:
        inflation_df["fecha"] = pd.to_datetime(inflation_df["fecha"])

    st.subheader("Visualizaciones Analíticas")
    chart_row_1_col_1, chart_row_1_col_2 = st.columns(2)

    with chart_row_1_col_1:
        st.markdown("#### Evolución histórica de cotizaciones del dólar")
        if dolares_df.empty:
            st.warning("No hay datos de cotizaciones para los filtros seleccionados.")
        else:
            fig_dolares = px.line(
                dolares_df,
                x="fecha",
                y="venta",
                color="tipo_cambio",
                markers=False,
                labels={
                    "fecha": "Fecha",
                    "venta": "Cotización de venta (ARS)",
                    "tipo_cambio": "Tipo de cambio",
                },
                template="plotly_dark",
            )
            fig_dolares.update_layout(hovermode="x unified", legend_title_text="Tipo de cambio")
            st.plotly_chart(fig_dolares, use_container_width=True)

    with chart_row_1_col_2:
        st.markdown("#### Evolución de la brecha cambiaria (Blue vs. Oficial)")
        if gap_df.empty:
            st.warning("No hay datos suficientes para calcular la brecha cambiaria en el período seleccionado.")
        else:
            fig_gap = go.Figure()
            fig_gap.add_trace(
                go.Scatter(
                    x=gap_df["fecha"],
                    y=gap_df["brecha_cambiaria_pct"],
                    mode="lines",
                    name="Brecha cambiaria (%)",
                    fill="tozeroy",
                    line=dict(color="#F59E0B", width=2),
                )
            )
            fig_gap.update_layout(
                template="plotly_dark",
                hovermode="x unified",
                xaxis_title="Fecha",
                yaxis_title="Brecha cambiaria (%)",
                legend_title_text="Indicador",
            )
            st.plotly_chart(fig_gap, use_container_width=True)

    chart_row_2_col_1, chart_row_2_col_2 = st.columns(2)

    with chart_row_2_col_1:
        st.markdown("#### Evolución del riesgo país")
        if risk_df.empty:
            st.warning("No hay datos de riesgo país para el período seleccionado.")
        else:
            fig_risk = go.Figure()
            fig_risk.add_trace(
                go.Scatter(
                    x=risk_df["fecha"],
                    y=risk_df["riesgo_pais"],
                    mode="lines",
                    name="Riesgo país (puntos)",
                    line=dict(color="#60A5FA", width=1.5),
                    opacity=0.45,
                )
            )
            fig_risk.add_trace(
                go.Scatter(
                    x=risk_df["fecha"],
                    y=risk_df["riesgo_pais_media_movil_7d"],
                    mode="lines",
                    name="Media móvil 7 días",
                    line=dict(color="#EF4444", width=2.5),
                )
            )
            fig_risk.update_layout(
                template="plotly_dark",
                hovermode="x unified",
                xaxis_title="Fecha",
                yaxis_title="Puntos básicos",
                legend_title_text="Indicador",
            )
            st.plotly_chart(fig_risk, use_container_width=True)

    with chart_row_2_col_2:
        st.markdown("#### Inflación mensual")
        if inflation_df.empty:
            st.warning("No hay datos de inflación para el período seleccionado.")
        else:
            inflation_plot_df = inflation_df.copy()
            inflation_plot_df["mes_label"] = inflation_plot_df["fecha"].dt.strftime("%Y-%m")
            fig_inflation = px.bar(
                inflation_plot_df,
                x="mes_label",
                y="inflacion_mensual_pct",
                text_auto=".2f",
                labels={
                    "mes_label": "Mes",
                    "inflacion_mensual_pct": "Inflación mensual (%)",
                },
                template="plotly_dark",
            )
            fig_inflation.update_traces(marker_color="#34D399", textposition="outside")
            fig_inflation.update_layout(
                hovermode="x unified",
                xaxis_title="Mes",
                yaxis_title="Inflación mensual (%)",
            )
            st.plotly_chart(fig_inflation, use_container_width=True)


def render_sql_queries() -> None:
    """Muestra las consultas analíticas almacenadas en DuckDB."""
    with st.expander("Ver Consultas SQL (DuckDB)", expanded=True):
        if SQL_PATH.exists():
            st.code(load_sql_file(str(SQL_PATH)), language="sql")
        else:
            st.warning("No se encontró el archivo sql/macro_queries.sql.")


last_update = get_last_update()
min_date, max_date = get_date_bounds()

st.title("Panel Macroeconómico de Argentina")
st.caption(
    "Dashboard de portafolio para análisis de variables macroeconómicas clave con datos reales de ArgentinaDatos."
)
st.info(f"**Última actualización automática del pipeline (UTC):** {last_update}")

with st.sidebar:
    st.header("Navegación")
    selected_section = st.radio(
        "Sección",
        options=NAV_OPTIONS,
        key="section_navigation",
    )
    if selected_section == NAV_PANEL:
        st.markdown("---")
        st.subheader("Filtros del panel")
        selected_date_range = st.date_input(
            "Rango de fechas",
            value=(min_date.date(), max_date.date()),
            min_value=min_date.date(),
            max_value=max_date.date(),
            key="panel_date_range",
        )
        selected_casas = st.multiselect(
            "Tipos de cambio",
            options=DOLAR_CASAS,
            default=DOLAR_CASAS,
            format_func=lambda casa: CASA_LABELS.get(casa, casa),
            key="panel_casas",
        )

if selected_section == NAV_PANEL:
    if isinstance(selected_date_range, tuple) and len(selected_date_range) == 2:
        start_date, end_date = selected_date_range
    else:
        start_date = min_date.date()
        end_date = max_date.date()

    if not selected_casas:
        st.warning(
            "Seleccioná al menos un tipo de cambio para visualizar la evolución de cotizaciones. "
            "Las demás secciones siguen disponibles desde la barra lateral."
        )

    render_macro_dashboard(start_date, end_date, selected_casas)
elif selected_section == NAV_PURCHASING_POWER:
    render_purchasing_power_simulator()
elif selected_section == NAV_ROTATION:
    render_dollar_rotation_simulator()
else:
    render_sql_queries()
