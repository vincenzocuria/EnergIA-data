from __future__ import annotations

from datetime import date


def _between(data: dict, path: tuple[str, ...], minimum: float, maximum: float) -> None:
    value: object = data
    for key in path:
        value = value[key]  # type: ignore[index]
    number = float(value)
    if not minimum <= number <= maximum:
        raise ValueError(
            f"{'.'.join(path)}={number} fuori intervallo [{minimum}, {maximum}]"
        )


def validate_dataset(data: dict) -> None:
    period = str(data["market_period"])
    year, month = (int(part) for part in period.split("-"))
    months_old = (date.today().year - year) * 12 + date.today().month - month
    if months_old < 0 or months_old > 4:
        raise ValueError(f"Indice mercato non recente: {period}")

    checks = [
        (("pun",), 0.001, 2.0),
        (("psv",), 0.01, 5.0),
        (("luce", "perditeRete"), 0.0, 0.2),
        (("luce", "traspFixedAnnual"), 1.0, 200.0),
        (("luce", "traspPowerAnnualPerKw"), 1.0, 100.0),
        (("luce", "traspEnergyPerKwh"), 0.001, 0.1),
        (("luce", "oneriFixedAnnualNonResidente"), 0.0, 300.0),
        (("luce", "oneriPerKwh"), 0.0, 0.2),
        (("luce", "accisePerKwh"), 0.0, 0.1),
        (("gas", "traspFixedAnnual"), 10.0, 300.0),
        (("gas", "traspEnergyPerSmc"), 0.001, 0.5),
        (("gas", "oneriPerSmc"), 0.0, 0.3),
        (("ivaDomestic",), 0.0, 0.3),
        (("ivaBusiness",), 0.0, 0.4),
    ]
    for path, minimum, maximum in checks:
        _between(data, path, minimum, maximum)

    business = data["luceBusiness"]["tiers"]
    if len(business) != 6:
        raise ValueError("Sono richieste sei fasce per gli usi non domestici")
    for index in range(len(business)):
        band = {"band": business[index]}
        _between(band, ("band", "traspFixedAnnual"), 5.0, 100.0)
        _between(band, ("band", "traspPowerAnnualPerKw"), 10.0, 100.0)
        _between(band, ("band", "traspEnergyPerKwh"), 0.001, 0.1)
        _between(band, ("band", "oneriFixedAnnual"), 0.0, 100.0)
        _between(band, ("band", "oneriPowerAnnualPerKw"), 0.0, 100.0)
        _between(band, ("band", "oneriPerKwh"), 0.0, 0.2)

    history = data["history"]
    if not history or history[-1]["month"] != period:
        raise ValueError("Lo storico non termina con il mese corrente")

    tiers = data["gas"]["acciseTiers"]
    if len(tiers) != 4:
        raise ValueError("Sono richiesti quattro scaglioni di accisa gas")
    limits = [float(tier["limit"]) for tier in tiers]
    if limits != sorted(limits):
        raise ValueError("Gli scaglioni gas non sono ordinati")
