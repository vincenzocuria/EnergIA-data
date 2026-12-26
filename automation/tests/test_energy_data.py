from __future__ import annotations

import unittest
from unittest.mock import patch

from openpyxl import Workbook

from datetime import date

import update_energy_data
from energy_data import arera_market
from energy_data.arera_market import parse_cmem_table, parse_pun_summary
from energy_data.electricity import _adjustments_from_workbook
from energy_data.electricity_business import _year_columns, low_voltage_band_rows
from energy_data.taxes import parse_adm_rates
from energy_data.validation import validate_dataset


class MarketParserTest(unittest.TestCase):
    def test_reads_monthly_pun_from_gme_summary(self) -> None:
        period, pun = parse_pun_summary(
            "€/MWh 2026 2025 % Assoluta\nBaseload 248,85 117,09 +112,5%\n"
            "Mercato del Giorno Prima \nNovembre 2026\nOfferte"
        )
        self.assertEqual(period, "2026-11")
        self.assertAlmostEqual(pun, 0.24885)

    def test_reads_psv_table_across_years(self) -> None:
        values = parse_cmem_table(
            [
                ["2026", "Euro/MWh", "Euro/GJ", "Euro/Smc*"],
                ["gennaio", "37,7508", "10,486333", "0,403934"],
                ["2025"],
                ["dicembre", "30,6528", "8,514667", "0,327985"],
            ]
        )
        self.assertEqual(values, {"2026-01": 0.403934, "2025-12": 0.327985})

    def test_uses_latest_month_published_by_both_sources(self) -> None:
        pun = {"2026-10": 0.23082, "2026-11": None}
        psv = {"2026-10": 0.945436, "2026-11": 0.964319}
        with (
            patch.object(arera_market, "_fetch_pun", side_effect=pun.get),
            patch.object(arera_market, "_fetch_psv", return_value=psv),
        ):
            values = arera_market.fetch_arera_market_values(date(2026, 12, 3))
        self.assertEqual(values.period, "2026-10")
        self.assertAlmostEqual(values.pun, 0.23082)
        self.assertEqual([row["month"] for row in values.history], ["2026-10"])


class BusinessParserTest(unittest.TestCase):
    ROWS = [
        ["lettera d)", "Altre utenze in bassa tensione con potenza disponibile fino a 16,5 kW"],
        [None, "- per potenze impegnate inferiori o uguali a 1.5 kW", 1],
        [None, "- per potenze impegnate superiori a 1.5 kW e inferiori o uguali a 3 kW", 2],
        [None, "- per potenze impegnate superiori a 3 kW e inferiori o uguali a 6 kW", 3],
        [None, "- per potenze impegnate superiori a 6 kW e inferiori o uguali a 10 kW", 4],
        [None, "- per potenze impegnate superiori a 10 kW", 5],
        [None, "Altre utenze in bassa tensione con potenza disponibile superiore a 16,5 kW", 6],
        ["lettera f)", "Altre utenze in media tensione con potenza disponibile fino a 100 kW", 7],
    ]

    def test_orders_low_voltage_bands(self) -> None:
        self.assertEqual(
            [row[2] for row in low_voltage_band_rows(self.ROWS)],
            [1, 2, 3, 4, 5, 6],
        )

    def test_uses_previous_year_until_new_tariffs_are_published(self) -> None:
        rows = [["", "Anno 2026", "Anno 2027"], ["d)", 534.71, None]]
        self.assertEqual(_year_columns(rows, 2027), [1])


class FallbackTest(unittest.TestCase):
    def test_a_missing_source_keeps_previous_values(self) -> None:
        def broken() -> dict:
            raise RuntimeError("HTTP 403")

        previous = {"values": {"a": 1}, "sources": {}}
        with patch("sys.stderr"):
            self.assertEqual(
                update_energy_data._attempt("luce", broken, previous),
                (previous, False),
            )
            with self.assertRaises(RuntimeError):
                update_energy_data._attempt("luce", broken, None)


class TaxParserTest(unittest.TestCase):
    def test_extracts_domestic_rates(self) -> None:
        text = """
        ACCISE SUL GAS NATURALE
        consumi fino a 120 m3 annui: € 0,044 per m3
        consumi superiori a 120 m3 annui e fino a 480 m3: € 0,175 per m3
        consumi superiori a 480 m3 annui e fino a 1560 m3: € 0,170 per m3
        consumi superiori a 1560 m3 annui: € 0,186 per m3
        ACCISE SULL' ENERGIA ELETTRICA
        per qualsiasi applicazione nelle abitazioni € 0,0227 per ogni kWh
        """
        values = parse_adm_rates(text, "fixture.pdf")
        self.assertAlmostEqual(values.electricity_excise_per_kwh, 0.0227)
        self.assertEqual(
            [tier["rate"] for tier in values.gas_excise_tiers],
            [0.044, 0.175, 0.170, 0.186],
        )


class ElectricityParserTest(unittest.TestCase):
    @patch("energy_data.electricity.workbook")
    def test_aggregates_uc3_and_uc6(self, load_workbook) -> None:
        book = Workbook()
        sheet = book.active
        sheet.title = "Tabella 7"
        sheet.append(["Tabella 7: componenti tariffarie UC3 e UC6"])
        sheet.append([])
        sheet.append([])
        sheet.append([])
        sheet.append([])
        sheet.append([])
        sheet.append([])
        sheet.append(
            [
                "lettera a)",
                "Utenza domestica in bassa tensione",
                0.276,
                None,
                19.88,
                0.007,
            ]
        )
        load_workbook.return_value = book

        power, energy = _adjustments_from_workbook("fixture.xlsx")

        self.assertAlmostEqual(power, 0.1988)
        self.assertAlmostEqual(energy, 0.00283)


class ValidationTest(unittest.TestCase):
    def test_rejects_implausible_market_value(self) -> None:
        data = {
            "market_period": "2026-06",
            "pun": 99,
            "psv": 0.5,
            "luce": {
                "perditeRete": 0.1,
                "traspFixedAnnual": 23,
                "traspPowerAnnualPerKw": 23,
                "traspEnergyPerKwh": 0.012,
                "oneriFixedAnnualNonResidente": 95,
                "oneriPerKwh": 0.033,
                "accisePerKwh": 0.0227,
            },
            "gas": {
                "traspFixedAnnual": 70,
                "traspEnergyPerSmc": 0.08,
                "oneriPerSmc": 0.04,
                "acciseTiers": [
                    {"limit": 120, "rate": 0.044},
                    {"limit": 480, "rate": 0.175},
                    {"limit": 1560, "rate": 0.170},
                    {"limit": 999999, "rate": 0.186},
                ],
            },
            "ivaDomestic": 0.1,
            "ivaBusiness": 0.22,
        }
        with self.assertRaises(ValueError):
            validate_dataset(data)


if __name__ == "__main__":
    unittest.main()
