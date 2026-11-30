"""Cálculos del simulador de poder adquisitivo."""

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
        buy_price = buy_quote.buy_price_ars
        sell_price = sell_quote.sell_price_ars
        units_bought = None
        final_nominal_value = None
        messages: list[str] = []

        if buy_quote.effective_date is None:
            messages.append(f"sin cotización de venta para {casa} en el rango seleccionado")
        elif buy_price is None or buy_price <= 0:
            messages.append(f"cotización de venta inválida para {casa}")
        if sell_quote.effective_date is None:
            messages.append(f"sin cotización de compra para {casa} en el rango seleccionado")
        elif sell_price is None or sell_price <= 0:
            messages.append(f"cotización de compra inválida para {casa}")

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

        alternatives.append(
            SimulationAlternative(
                name=casa,
                label=casa,
                effective_buy_date=buy_quote.effective_date,
                effective_sell_date=sell_quote.effective_date,
                buy_exact=buy_quote.is_exact,
                sell_exact=sell_quote.is_exact,
                units_bought=units_bought,
                final_nominal_value=final_nominal_value,
                inflation_factor=inflation_factor,
                final_real_value=final_real_value,
                nominal_return_pct=calculate_return_pct(initial_amount, final_nominal_value),
                real_return_pct=calculate_return_pct(initial_amount, final_real_value),
                available=final_nominal_value is not None,
                message="; ".join(messages) if messages else "Cotizaciones exactas para las fechas seleccionadas.",
            )
        )

    return alternatives, inflation_factor, used_inflation_dates
