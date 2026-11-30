"""Pruebas focalizadas del simulador de poder adquisitivo."""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from purchasing_power import (  # noqa: E402
    calculate_inflation_factor,
    select_effective_quote,
    simulate_purchasing_power,
)


class PurchasingPowerTests(unittest.TestCase):
    """Valida conversiones, ajuste por inflación y manejo de datos faltantes."""

    def test_conversion_and_real_value_are_calculated_with_exact_quotes(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 2), "casa": "blue", "compra": 900.0, "venta": 1000.0},
                {"fecha": date(2024, 2, 2), "casa": "blue", "compra": 1200.0, "venta": 1300.0},
            ]
        )
        inflacion_df = pd.DataFrame([{"fecha": date(2024, 1, 31), "valor": 10.0}])

        alternatives, inflation_factor, used_dates = simulate_purchasing_power(
            1_000_000.0,
            date(2024, 1, 2),
            date(2024, 2, 2),
            dolares_df,
            inflacion_df,
        )
        blue = next(alternative for alternative in alternatives if alternative.name == "blue")

        self.assertEqual(used_dates, [date(2024, 1, 31)])
        self.assertAlmostEqual(inflation_factor, 1.10)
        self.assertAlmostEqual(blue.units_bought, 1000.0)
        self.assertAlmostEqual(blue.final_nominal_value, 1_200_000.0)
        self.assertAlmostEqual(blue.final_real_value, 1_200_000.0 / 1.10, places=2)
        self.assertAlmostEqual(blue.nominal_return_pct, 20.0)
        self.assertAlmostEqual(blue.real_return_pct, 9.0909, places=3)

    def test_inflation_uses_compound_product_instead_of_sum(self) -> None:
        inflacion_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 31), "valor": 10.0},
                {"fecha": date(2024, 2, 29), "valor": 5.0},
            ]
        )

        factor, used_dates = calculate_inflation_factor(
            inflacion_df, date(2023, 12, 31), date(2024, 2, 29)
        )

        self.assertEqual(used_dates, [date(2024, 1, 31), date(2024, 2, 29)])
        self.assertAlmostEqual(factor, 1.155)
        self.assertNotAlmostEqual(factor, 1.15)

    def test_missing_quote_is_reported_without_inventing_values(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 2), "casa": "blue", "compra": None, "venta": 1000.0},
                {"fecha": date(2024, 2, 2), "casa": "blue", "compra": None, "venta": 1300.0},
            ]
        )

        alternatives, _, _ = simulate_purchasing_power(
            1_000_000.0,
            date(2024, 1, 2),
            date(2024, 2, 2),
            dolares_df,
            pd.DataFrame(),
        )
        blue = next(alternative for alternative in alternatives if alternative.name == "blue")

        self.assertFalse(blue.available)
        self.assertIsNone(blue.final_nominal_value)
        self.assertIsNone(blue.final_real_value)
        self.assertIn("sin cotización de compra", blue.message)

    def test_invalid_period_raises_clear_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "fecha final debe ser igual o posterior"):
            simulate_purchasing_power(
                1_000_000.0,
                date(2024, 3, 1),
                date(2024, 2, 1),
                pd.DataFrame(),
                pd.DataFrame(),
            )

    def test_effective_quote_excludes_out_of_range_observations(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 1), "casa": "oficial", "compra": 800.0, "venta": 820.0},
                {"fecha": date(2024, 1, 5), "casa": "oficial", "compra": 850.0, "venta": 870.0},
            ]
        )

        selection = select_effective_quote(
            dolares_df,
            "oficial",
            date(2024, 1, 3),
            "venta",
            date(2024, 1, 1),
            date(2024, 1, 4),
        )

        self.assertEqual(selection.effective_date, date(2024, 1, 1))
        self.assertFalse(selection.is_exact)
        self.assertEqual(selection.buy_price_ars, 820.0)

        no_selection = select_effective_quote(
            dolares_df,
            "oficial",
            date(2024, 1, 3),
            "venta",
            date(2024, 1, 2),
            date(2024, 1, 4),
        )
        self.assertIsNone(no_selection.effective_date)


if __name__ == "__main__":
    unittest.main()
