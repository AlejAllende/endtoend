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
    calculate_optimal_coverage,
    select_effective_quote,
    simulate_dollar_rotation,
    simulate_purchasing_power,
)


def build_test_alternatives(sell_price: float | None) -> list:
    """Genera alternativas simples para probar la calculadora de cobertura."""
    dolares_df = pd.DataFrame(
        [
            {"fecha": date(2024, 1, 2), "casa": "blue", "compra": None, "venta": 1000.0},
            {"fecha": date(2024, 2, 2), "casa": "blue", "compra": sell_price, "venta": 1300.0},
        ]
    )
    inflacion_df = pd.DataFrame([{"fecha": date(2024, 1, 31), "valor": 10.0}])
    alternatives, _, _ = simulate_purchasing_power(
        1_000_000.0,
        date(2024, 1, 2),
        date(2024, 2, 2),
        dolares_df,
        inflacion_df,
    )
    return alternatives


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

    def test_rotation_between_different_dollars(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 2), "casa": "blue", "compra": 900.0, "venta": 1000.0},
                {"fecha": date(2024, 1, 2), "casa": "bolsa", "compra": 1100.0, "venta": 1150.0},
                {"fecha": date(2024, 2, 2), "casa": "blue", "compra": 1200.0, "venta": 1300.0},
                {"fecha": date(2024, 2, 2), "casa": "bolsa", "compra": 1400.0, "venta": 1450.0},
            ]
        )
        inflacion_df = pd.DataFrame([{"fecha": date(2024, 1, 31), "valor": 10.0}])

        results, inflation_factor, _ = simulate_dollar_rotation(
            1_000_000.0,
            date(2024, 1, 2),
            date(2024, 2, 2),
            dolares_df,
            inflacion_df,
        )
        result_lookup = {(result.buy_casa, result.sell_casa): result for result in results}
        blue_to_bolsa = result_lookup[("blue", "bolsa")]

        self.assertEqual(len(results), 16)
        self.assertAlmostEqual(inflation_factor, 1.10)
        self.assertAlmostEqual(blue_to_bolsa.units_bought, 1000.0)
        self.assertAlmostEqual(blue_to_bolsa.final_nominal_value, 1_400_000.0)
        self.assertAlmostEqual(blue_to_bolsa.final_real_value, 1_400_000.0 / 1.10, places=2)
        self.assertAlmostEqual(blue_to_bolsa.real_return_pct, 27.2727, places=3)
        best_result = max(
            (result for result in results if result.available),
            key=lambda result: result.final_real_value,
        )
        self.assertEqual((best_result.buy_casa, best_result.sell_casa), ("blue", "bolsa"))

    def test_rotation_same_casa_reflects_spread(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 2), "casa": "blue", "compra": 900.0, "venta": 1000.0},
                {"fecha": date(2024, 2, 2), "casa": "blue", "compra": 1200.0, "venta": 1300.0},
            ]
        )

        results, _, _ = simulate_dollar_rotation(
            1_000_000.0,
            date(2024, 1, 2),
            date(2024, 2, 2),
            dolares_df,
            pd.DataFrame(),
        )
        blue_to_blue = next(
            result
            for result in results
            if result.buy_casa == "blue" and result.sell_casa == "blue"
        )

        self.assertEqual(blue_to_blue.buy_price_ars, 1000.0)
        self.assertEqual(blue_to_blue.sell_price_ars, 1200.0)
        self.assertAlmostEqual(blue_to_blue.final_nominal_value, 1_200_000.0)

    def test_rotation_missing_quote_is_reported(self) -> None:
        dolares_df = pd.DataFrame(
            [
                {"fecha": date(2024, 1, 2), "casa": "blue", "compra": 900.0, "venta": 1000.0},
                {"fecha": date(2024, 2, 2), "casa": "bolsa", "compra": None, "venta": 1450.0},
            ]
        )

        results, _, _ = simulate_dollar_rotation(
            1_000_000.0,
            date(2024, 1, 2),
            date(2024, 2, 2),
            dolares_df,
            pd.DataFrame(),
        )
        blue_to_bolsa = next(
            result
            for result in results
            if result.buy_casa == "blue" and result.sell_casa == "bolsa"
        )

        self.assertFalse(blue_to_bolsa.available)
        self.assertIsNone(blue_to_bolsa.final_nominal_value)
        self.assertIn("sin cotización de compra para bolsa", blue_to_bolsa.message)

    def test_rotation_invalid_period_raises_clear_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "fecha final debe ser igual o posterior"):
            simulate_dollar_rotation(
                1_000_000.0,
                date(2024, 3, 1),
                date(2024, 2, 1),
                pd.DataFrame(),
                pd.DataFrame(),
            )

    def test_optimal_coverage_prefers_dollar_when_real_value_is_higher(self) -> None:
        alternatives = build_test_alternatives(1200.0)

        analysis = calculate_optimal_coverage(1_000_000.0, alternatives, 25.0)
        blue_scenarios = analysis.scenarios_by_casa["blue"]
        pesos_alternative = next(item for item in alternatives if item.name == "mantener_pesos")
        blue_alternative = next(item for item in alternatives if item.name == "blue")

        self.assertEqual(
            [scenario.coverage_pct for scenario in blue_scenarios],
            [0.0, 25.0, 50.0, 75.0, 100.0],
        )
        self.assertAlmostEqual(
            blue_scenarios[2].final_real_value,
            0.5 * pesos_alternative.final_real_value
            + 0.5 * blue_alternative.final_real_value,
        )
        self.assertEqual(analysis.best_by_casa["blue"].coverage_pct, 100.0)
        self.assertEqual(analysis.best_overall.casa, "blue")

    def test_optimal_coverage_prefers_pesos_when_dollar_real_value_is_lower(self) -> None:
        alternatives = build_test_alternatives(900.0)

        analysis = calculate_optimal_coverage(1_000_000.0, alternatives, 5.0)

        self.assertEqual(analysis.best_by_casa["blue"].coverage_pct, 0.0)
        self.assertEqual(analysis.best_overall.coverage_pct, 0.0)

    def test_optimal_coverage_skips_dollars_without_valid_results(self) -> None:
        alternatives = build_test_alternatives(None)

        analysis = calculate_optimal_coverage(1_000_000.0, alternatives, 10.0)

        self.assertEqual(analysis.scenarios_by_casa["blue"], [])
        self.assertIsNone(analysis.best_by_casa["blue"])

    def test_optimal_coverage_rejects_invalid_step(self) -> None:
        with self.assertRaisesRegex(ValueError, "paso del barrido"):
            calculate_optimal_coverage(1_000_000.0, [], 0.0)


if __name__ == "__main__":
    unittest.main()
