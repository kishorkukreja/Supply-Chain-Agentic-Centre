# SC Signals Lab

Working supply chain agents for logistics, distribution and inventory, built one tutorial a week through 2027.

The rule throughout: Python solvers do the arithmetic. Language models choose tools and explain results. No model ever calculates a safety stock.

## Start here

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs Python and every package for you. You do not need an API key.

```bash
git clone https://github.com/kishorkukreja/Supply-Chain-Agentic-Centre.git
cd Supply-Chain-Agentic-Centre
uv sync
uv run python month-01-safety-stock-lead-time/w1/report.py
uv run pytest
```

## Tutorials

| Month | Week | Tutorial |
|---|---|---|
| 1. Safety stock and lead-time variance | 1 | [Your safety stock is sized on a lead time your suppliers don't hit](month-01-safety-stock-lead-time/w1/README.md) |
| | 1, Excel add-on | [Safety stock in Excel: where the spreadsheet formula breaks](month-01-safety-stock-lead-time/w1/excel/README.md) |
| | 2 | [Your inventory position still counts orders that are already late](month-01-safety-stock-lead-time/w2/README.md) |

## The data

Northfield Pantry is a fictional grocery company with 3 plants, 6 distribution centres (DCs) and 40 products bought from 8 countries. Every company, supplier and number is invented.

Each week folder has a `data` folder with the tables that week uses, as CSV files you can open in Excel. The full set is in [`shared/data/northfield`](shared/data/northfield) as Parquet and CSV. Each month adds the tables it needs.

| Table | One row per | Rows |
|---|---|---|
| `sku_master` | product | 40 |
| `locations` | plant, DC, port or customer zone | 18 |
| `orders_receipts` | replenishment order line | 3,753 |
| `outbound_issues` | product, DC and week | 12,480 |
| `inventory_snapshots` | product, DC and week | 12,480 |

The history runs for 104 weeks, from 30 December 2024 to 27 December 2026. To rebuild the files, run `uv run python -m shared.data.generate_northfield`. The generator is seeded, and tests check that it reproduces the committed files and that every week folder holds an exact copy.

## Licence

[MIT](LICENSE). Use, change and share the code and data, and keep the copyright notice.
