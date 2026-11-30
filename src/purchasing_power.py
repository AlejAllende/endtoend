"""Cálculos de poder adquisitivo, cobertura óptima y rotación entre dólares."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

SIMULATION_CASAS = ("oficial", "blue", "bolsa", "contadoconliqui")


@dataclass(frozen=True)
class QuoteSelection:
    """Cotización efectiva utilizada para una fecha solicitada."""

    requested_date: date
    effective_date: date | None
    buy_price_ars: float | None
    sell_price_ars: float | None

    @property
    def is_exact(self) -> bool:
        """Indica si la fecha efectiva coincide con la fecha solicitada."""
        return self.effective_date == self.requested_date


@dataclass(frozen=True)
class SimulationAlternative:
    """Resultado nominal y real de una alternativa del simulador."""

    name: str
    label: str
    effective_buy_date: date | None
    effective_sell_date: date | None
    buy_exact: bool
    sell_exact: bool
    units_bought: float | None
    final_nominal_value: float | None
    inflation_factor: float
    final_real_value: float | None
    nominal_return_pct: float | None
    real_return_pct: float | None
    available: bool
    message: str


@dataclass(frozen=True)
class CoverageScenario:
    """Escenario de cobertura parcial entre pesos y un dólar."""

    casa: str
    coverage_pct: float
    pesos_weight: float
    dollar_weight: float
    final_nominal_value: float
    final_real_value: float
    nominal_return_pct: float
    real_return_pct: float


@dataclass(frozen=True)
class CoverageAnalysis:
    """Resultados del barrido de cobertura por dólar y mejor combinación global."""

    scenarios_by_casa: dict[str, list[CoverageScenario]]
    best_by_casa: dict[str, CoverageScenario | None]
    best_overall: CoverageScenario | None


@dataclass(frozen=True)
class RotationResult:
    """Resultado de comprar un dólar y vender otro en fechas distintas."""

    buy_casa: str
    sell_casa: str
    effective_buy_date: date | None
    effective_sell_date: date | None
    buy_exact: bool
    sell_exact: bool
    buy_price_ars: float | None
    sell_price_ars: float | None
    units_bought: float | None
    final_nominal_value: float | None
    inflation_factor: float
    final_real_value: float | None
    nominal_return_pct: float | None
    real_return_pct: float | None
    available: bool
    message: str

    @property
    def label(self) -> str:
        """Etiqueta legible de la combinación de compra y venta."""
        return f"{self.buy_casa} -> {self.sell_casa}"


def normalize_date(value: date | pd.Timestamp | str) -> date:
    """Convierte una fecha a date de Python."""
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, date):
        return value
    return pd.to_datetime(value).date()


def validate_period(
    start_date: date | pd.Timestamp | str,
    end_date: date | pd.Timestamp | str,
) -> str | None:
    """Valida que el período seleccionado sea cronológicamente correcto."""
    start = normalize_date(start_date)
    end = normalize_date(end_date)
    if end < start:
        return "La fecha final debe ser igual o posterior a la fecha inicial."
    return None


def select_effective_quote(
    dolares_df: pd.DataFrame,
    casa: str,
    target_date: date | pd.Timestamp | str,
    field: str,
    range_start: date | pd.Timestamp | str | None = None,
    range_end: date | pd.Timestamp | str | None = None,
) -> QuoteSelection:
    """Selecciona la última cotización disponible hacia atrás, sin interpolar ni inventar datos."""
    target = normalize_date(target_date)
    if field not in {"venta", "compra"}:
        raise ValueError("El campo solicitado debe ser 'venta' o 'compra'.")

    lower_bound = normalize_date(range_start) if range_start is not None else target
    upper_bound = normalize_date(range_end) if range_end is not None else target
    if target < lower_bound or target > upper_bound:
        return QuoteSelection(target, None, None, None)

    if dolares_df.empty:
        return QuoteSelection(target, None, None, None)

    data = dolares_df.copy()
    data["fecha"] = pd.to_datetime(data["fecha"]).dt.date
    data = data[
        (data["casa"] == casa)
        & data[field].notna()
        & (data["fecha"] >= lower_bound)
        & (data["fecha"] <= min(target, upper_bound))
    ]
    if data.empty:
        return QuoteSelection(target, None, None, None)

    latest = data.sort_values("fecha").iloc[-1]
    effective_date = latest["fecha"]
    buy_price = float(latest["venta"]) if pd.notna(latest["venta"]) else None
    sell_price = float(latest["compra"]) if pd.notna(latest["compra"]) else None
    return QuoteSelection(target, effective_date, buy_price, sell_price)


def calculate_inflation_factor(
    inflacion_df: pd.DataFrame,
    start_date: date | pd.Timestamp | str,
    end_date: date | pd.Timestamp | str,
) -> tuple[float, list[date]]:
    """Calcula el factor compuesto de inflación usando observaciones mensuales completas."""
    start = normalize_date(start_date)
    end = normalize_date(end_date)
    if end < start:
        raise ValueError("La fecha final debe ser igual o posterior a la fecha inicial.")

    if inflacion_df.empty:
        return 1.0, []

    data = inflacion_df.copy()
    data["fecha"] = pd.to_datetime(data["fecha"]).dt.date
    data = data[(data["fecha"] > start) & (data["fecha"] <= end) & data["valor"].notna()]
    data = data.sort_values("fecha")

    factor = 1.0
    used_dates: list[date] = []
    for _, row in data.iterrows():
        factor *= 1 + float(row["valor"]) / 100
        used_dates.append(row["fecha"])
    return factor, used_dates


def calculate_final_real_value(
    initial_amount: float,
    final_nominal_value: float | None,
    inflation_factor: float,
) -> float | None:
    """Ajusta el valor nominal final por inflación."""
    if final_nominal_value is None:
        return None
    if initial_amount <= 0 or inflation_factor <= 0:
        return None
    return float(final_nominal_value) / float(inflation_factor)


def calculate_return_pct(initial_amount: float, final_value: float | None) -> float | None:
    """Calcula el rendimiento porcentual respecto del monto inicial."""
    if final_value is None or initial_amount <= 0:
        return None
    return ((float(final_value) - float(initial_amount)) / float(initial_amount)) * 100


def _build_conversion_fields(
    initial_amount: float,
    buy_quote: QuoteSelection,
    sell_quote: QuoteSelection,
    inflation_factor: float,
    buy_casa: str,
    sell_casa: str,
) -> dict:
    """Calcula los campos comunes de una conversión y arma los mensajes de datos faltantes."""
    buy_price = buy_quote.buy_price_ars
    sell_price = sell_quote.sell_price_ars
    units_bought = None
    final_nominal_value = None
    messages: list[str] = []

    if buy_quote.effective_date is None:
        messages.append(f"sin cotización de venta para {buy_casa} en el rango seleccionado")
    elif buy_price is None or buy_price <= 0:
        messages.append(f"cotización de venta inválida para {buy_casa}")
    if sell_quote.effective_date is None:
        messages.append(f"sin cotización de compra para {sell_casa} en el rango seleccionado")
    elif sell_price is None or sell_price <= 0:
        messages.append(f"cotización de compra inválida para {sell_casa}")

    if not messages and buy_price and sell_price and buy_price > 0:
        units_bought = float(initial_amount) / float(buy_price)
        final_nominal_value = units_bought * float(sell_price)

    final_real_value = calculate_final_real_value(initial_amount, final_nominal_value, inflation_factor)
    if buy_quote.effective_date and not buy_quote.is_exact:
        messages.append(
            f"compra ajustada al {buy_quote.effective_date.isoformat()} (última cotización disponible)"
        )
    if sell_quote.effective_date and not sell_quote.is_exact:
        messages.append(
            f"venta ajustada al {sell_quote.effective_date.isoformat()} (última cotización disponible)"
        )

    return {
        "buy_price_ars": buy_price,
        "sell_price_ars": sell_price,
        "units_bought": units_bought,
        "final_nominal_value": final_nominal_value,
        "final_real_value": final_real_value,
        "nominal_return_pct": calculate_return_pct(initial_amount, final_nominal_value),
        "real_return_pct": calculate_return_pct(initial_amount, final_real_value),
        "available": final_nominal_value is not None,
        "message": "; ".join(messages) if messages else "Cotizaciones exactas para las fechas seleccionadas.",
    }


def simulate_purchasing_power(
    initial_amount: float,
    start_date: date | pd.Timestamp | str,
    end_date: date | pd.Timestamp | str,
    dolares_df: pd.DataFrame,
    inflacion_df: pd.DataFrame,
) -> tuple[list[SimulationAlternative], float, list[date]]:
    """Simula mantener pesos o convertir a cada dólar y ajusta los resultados por inflación."""
    if initial_amount <= 0:
        raise ValueError("El monto inicial debe ser mayor que cero.")

    period_error = validate_period(start_date, end_date)
    if period_error:
        raise ValueError(period_error)

    start = normalize_date(start_date)
    end = normalize_date(end_date)
    inflation_factor, used_inflation_dates = calculate_inflation_factor(inflacion_df, start, end)
    alternatives: list[SimulationAlternative] = []

    pesos_real_value = calculate_final_real_value(initial_amount, float(initial_amount), inflation_factor)
    alternatives.append(
        SimulationAlternative(
            name="mantener_pesos",
            label="Mantener pesos",
            effective_buy_date=start,
            effective_sell_date=end,
            buy_exact=True,
            sell_exact=True,
            units_bought=None,
            final_nominal_value=float(initial_amount),
            inflation_factor=inflation_factor,
            final_real_value=pesos_real_value,
            nominal_return_pct=calculate_return_pct(initial_amount, float(initial_amount)),
            real_return_pct=calculate_return_pct(initial_amount, pesos_real_value),
            available=True,
            message="El monto nominal se mantiene sin conversiones.",
        )
    )

    for casa in SIMULATION_CASAS:
        buy_quote = select_effective_quote(dolares_df, casa, start, "venta", start, end)
        sell_quote = select_effective_quote(dolares_df, casa, end, "compra", start, end)
        fields = _build_conversion_fields(
            initial_amount, buy_quote, sell_quote, inflation_factor, casa, casa
        )

        alternatives.append(
            SimulationAlternative(
                name=casa,
                label=casa,
                effective_buy_date=buy_quote.effective_date,
                effective_sell_date=sell_quote.effective_date,
                buy_exact=buy_quote.is_exact,
                sell_exact=sell_quote.is_exact,
                units_bought=fields["units_bought"],
                final_nominal_value=fields["final_nominal_value"],
                inflation_factor=inflation_factor,
                final_real_value=fields["final_real_value"],
                nominal_return_pct=fields["nominal_return_pct"],
                real_return_pct=fields["real_return_pct"],
                available=fields["available"],
                message=fields["message"],
            )
        )

    return alternatives, inflation_factor, used_inflation_dates


def calculate_optimal_coverage(
    initial_amount: float,
    alternatives: list[SimulationAlternative],
    step_pct: float = 5.0,
) -> CoverageAnalysis:
    """Barrer combinaciones lineales entre pesos y cada dólar usando resultados existentes."""
    if initial_amount <= 0:
        raise ValueError("El monto inicial debe ser mayor que cero.")
    if step_pct <= 0 or step_pct > 100:
        raise ValueError("El paso del barrido debe estar entre 0 y 100.")

    pesos_alternative = next(
        (alternative for alternative in alternatives if alternative.name == "mantener_pesos"),
        None,
    )
    if pesos_alternative is None or pesos_alternative.final_real_value is None:
        raise ValueError("No hay resultados disponibles para mantener pesos.")

    coverage_values: list[float] = []
    current_coverage = 0.0
    while current_coverage < 100:
        coverage_values.append(round(current_coverage, 10))
        current_coverage += step_pct
    coverage_values.append(100.0)

    scenarios_by_casa: dict[str, list[CoverageScenario]] = {}
    best_by_casa: dict[str, CoverageScenario | None] = {}

    for casa in SIMULATION_CASAS:
        dollar_alternative = next(
            (alternative for alternative in alternatives if alternative.name == casa),
            None,
        )
        if (
            dollar_alternative is None
            or not dollar_alternative.available
            or dollar_alternative.final_real_value is None
            or dollar_alternative.final_nominal_value is None
        ):
            scenarios_by_casa[casa] = []
            best_by_casa[casa] = None
            continue

        scenarios: list[CoverageScenario] = []
        for coverage_pct in coverage_values:
            dollar_weight = coverage_pct / 100
            pesos_weight = 1 - dollar_weight
            final_nominal_value = (
                pesos_weight * float(pesos_alternative.final_nominal_value)
                + dollar_weight * float(dollar_alternative.final_nominal_value)
            )
            final_real_value = (
                pesos_weight * float(pesos_alternative.final_real_value)
                + dollar_weight * float(dollar_alternative.final_real_value)
            )
            scenarios.append(
                CoverageScenario(
                    casa=casa,
                    coverage_pct=coverage_pct,
                    pesos_weight=pesos_weight,
                    dollar_weight=dollar_weight,
                    final_nominal_value=final_nominal_value,
                    final_real_value=final_real_value,
                    nominal_return_pct=calculate_return_pct(initial_amount, final_nominal_value),
                    real_return_pct=calculate_return_pct(initial_amount, final_real_value),
                )
            )

        scenarios_by_casa[casa] = scenarios
        best_by_casa[casa] = max(scenarios, key=lambda scenario: scenario.final_real_value)

    best_overall = max(
        (scenario for scenario in best_by_casa.values() if scenario is not None),
        key=lambda scenario: scenario.final_real_value,
        default=None,
    )
    return CoverageAnalysis(scenarios_by_casa, best_by_casa, best_overall)


def simulate_dollar_rotation(
    initial_amount: float,
    start_date: date | pd.Timestamp | str,
    end_date: date | pd.Timestamp | str,
    dolares_df: pd.DataFrame,
    inflacion_df: pd.DataFrame,
) -> tuple[list[RotationResult], float, list[date]]:
    """Simula todas las combinaciones de compra y venta entre tipos de dólar."""
    if initial_amount <= 0:
        raise ValueError("El monto inicial debe ser mayor que cero.")

    period_error = validate_period(start_date, end_date)
    if period_error:
        raise ValueError(period_error)

    start = normalize_date(start_date)
    end = normalize_date(end_date)
    inflation_factor, used_inflation_dates = calculate_inflation_factor(inflacion_df, start, end)

    buy_quotes = {
        casa: select_effective_quote(dolares_df, casa, start, "venta", start, end)
        for casa in SIMULATION_CASAS
    }
    sell_quotes = {
        casa: select_effective_quote(dolares_df, casa, end, "compra", start, end)
        for casa in SIMULATION_CASAS
    }

    results: list[RotationResult] = []
    for buy_casa in SIMULATION_CASAS:
        buy_quote = buy_quotes[buy_casa]
        for sell_casa in SIMULATION_CASAS:
            sell_quote = sell_quotes[sell_casa]
            fields = _build_conversion_fields(
                initial_amount, buy_quote, sell_quote, inflation_factor, buy_casa, sell_casa
            )
            results.append(
                RotationResult(
                    buy_casa=buy_casa,
                    sell_casa=sell_casa,
                    effective_buy_date=buy_quote.effective_date,
                    effective_sell_date=sell_quote.effective_date,
                    buy_exact=buy_quote.is_exact,
                    sell_exact=sell_quote.is_exact,
                    buy_price_ars=fields["buy_price_ars"],
                    sell_price_ars=fields["sell_price_ars"],
                    units_bought=fields["units_bought"],
                    final_nominal_value=fields["final_nominal_value"],
                    inflation_factor=inflation_factor,
                    final_real_value=fields["final_real_value"],
                    nominal_return_pct=fields["nominal_return_pct"],
                    real_return_pct=fields["real_return_pct"],
                    available=fields["available"],
                    message=fields["message"],
                )
            )

    return results, inflation_factor, used_inflation_dates
