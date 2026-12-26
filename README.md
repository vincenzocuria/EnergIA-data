# EnergIA-data

Dati energetici ufficiali letti dall'app EnergIA (`data/indices.json`).

| Dato | Fonte | Frequenza |
|---|---|---|
| PUN mensile e storico di 12 mesi | GME, sintesi mensile | mensile, verso il 20 del mese dopo |
| PSV mensile (CMEM,m) e storico | ARERA | mensile, entro i primi giorni del mese dopo |
| Rete e oneri luce, abitazioni e altri usi in bassa tensione | ARERA | annuale (rete), trimestrale (oneri) |
| Rete e oneri gas | ARERA | annuale (rete), trimestrale (oneri) |
| Accise | ADM | quando cambiano |

## Aggiornamento

```
pip install -r automation/requirements.txt
python automation/update_energy_data.py --output data/indices.json
cd automation && python -m unittest discover -s tests
```

Se una fonte non risponde, il dato di prima resta e lo script stampa un `AVVISO`.
Se mancano PUN e PSV, lo script si ferma con un errore.

A inizio anno ARERA pubblica nuove tabelle di rete: aggiornare gli indirizzi
`*_FALLBACK` in `automation/energy_data/electricity_business.py`.

Questo repository non usa GitHub Actions. Su Windows `automation/run_update.ps1`,
lanciato ogni settimana dall'Utilità di pianificazione, pubblica solo quando esce
un valore nuovo e scrive l'esito in `update.log`.
