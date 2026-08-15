from __future__ import annotations

import unittest
from unittest.mock import patch

from openpyxl import Workbook

from energy_data.arera_market import parse_psv_release, parse_pun_bulletin
from energy_data.electricity import _adjustments_from_workbook
from energy_data.market import (
    CURRENT_MARKET_CSV,
    fetch_market_values,
    parse_market_csv,
)
from energy_data.taxes import parse_adm_rates
from energy_data.validation import validate_dataset


class MarketParserTest(unittest.TestCase):
    def test_selects_latest_complete_month(self) -> None:
        content = (
            "AnnoMese;PUN (€/kWh);PSV (€/Smc)\n"
            "202601;0,132665;0,403873\n"
            "202602;0,114405;0,373841\n"
        )
        values = parse_market_csv(content, "fixture.csv")
        self.assertEqual(values.period, "2026-02")
        self.assertAlmostEqual(values.pun, 0.114405)
        self.assertAlmostEqual(values.psv, 0.373841)

    @patch("energy_data.market.get_text")
    @patch("energy_data.market.links")
    def test_uses_direct_csv_when_open_data_page_is_blocked(
        self, discover_links, download_csv
    ) -> None:
        discover_links.side_effect = RuntimeError("HTTP 403")
        download_csv.return_value = (
            "AnnoMese;PUN (€/kWh);PSV (€/Smc)\n"
            "202606;0,132505;0,504194\n"
        )

        values = fetch_market_values()

        download_csv.assert_called_once_with(CURRENT_MARKET_CSV)
        self.assertEqual(values.period, "2026-06")

    def test_extracts_monthly_arera_market_values(self) -> None:
        pun_period, pun = parse_pun_bulletin(
            "13/08/2026 Luglio 2026(6) Anno 2025(6) "
            "PUN index GME(1) 174,5 183,8 157,0 115,9"
        )
        psv_period, psv = parse_psv_release(
            "per il mese di luglio 2026 "
            "Componente CMEM,m 15,747972 0,606612 56,6927"
        )

        self.assertEqual(pun_period, "2026-07")
        self.assertAlmostEqual(pun, 0.157)
        self.assertEqual(psv_period, "2026-07")
        self.assertAlmostEqual(psv, 0.606612)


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
