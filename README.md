# MacroMind

MacroMind compares ways to forecast Brazil’s monthly consumer price inflation (IPCA). Its dashboard shows how forecast errors varied across models, time periods and forecast horizons. This matters because a model that performs well in one period can be less useful under different economic conditions.

## What the study found

- A historical backtest made **4,320 forecasts** on the official IPCA series, covering 96 starting months and horizons of one, three and six months.
- A model based on boosted trees had smaller average errors than a seasonal time-series model in **4 of 9** settings. One comparison had a paired interval entirely in its favor, while a separate test of squared forecast errors did not find a statistically significant difference after adjustment.
- Ridge regression had the lowest mean absolute error in **5 of 9** settings. Relative performance changed across windows and periods.

The backtest uses the series available when it was downloaded and assumes a publication delay. It provides a retrospective comparison, with live performance still unverified.

## Open the dashboard

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m streamlit run app.py --server.address 127.0.0.1
```

Choose **Pesquisa reproduzível** to open the archived summary without a database. See the [technical guide](TECHNICAL.md), [full results](RESULTS.md), and [information availability and limitations](METHODOLOGY.md).

The project code is available under the [MIT License](LICENSE).
