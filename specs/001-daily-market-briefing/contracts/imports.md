# Contract: Imports

CSV files are UTF-8 with a header row. Dates are `YYYY-MM-DD`. A row without a source URL is rejected.

| File | Columns |
|---|---|
| `economy.csv` | key, metric, country, period, value, unit, previous_value, source_name, source_url, published_at |
| `fund_holdings.csv` | security, fund_code, fund_name, weight_pct, fund_count, as_of, source_url |
| `calendar.csv` | date, time_bkk, event, country, consensus, prior, source_name, source_url |
| `set_news.csv` | ticker, headline, metric, value, unit, period, previous_value, set_url, published_at |

`fund_count` is the total number of funds holding the security and repeats on each row. The company's
future export uses the `fund_holdings.csv` columns.

Manual voice clips go in `data/voice/<date>/<audience>/in/` as `001.mp3`, `002.mp3` and so on, matching the exported text files.

`imports/evidence.csv` holds second sources found by hand: key, value, unit, period, moment, source_name, source_url, published_at. Site quality is set in `config/source_quality.yaml`; a site not listed there never confirms a fact.
