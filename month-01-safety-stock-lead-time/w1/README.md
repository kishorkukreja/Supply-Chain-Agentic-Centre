# Your safety stock is sized on a lead time your suppliers don't hit

Month 1, week 1. You will measure what suppliers really do, then size a buffer on it.

Northfield Pantry buys chilled spring roll wrappers from Vietnam for its Rotterdam DC. The supplier promises 45 days. Northfield sets a reorder point of 1,384 units on that promise and believes it has bought a 95% service level.

The receipts say it bought 68%.

## Run it

From the top of the repo:

```bash
uv sync
uv run python month-01-safety-stock-lead-time/w1/report.py
```

The report prints three products at the same DC. This is the last one:

```
NF-CH-014 Spring roll wrappers at RTM
  demand     26.3 a day, std dev 18.2
  promised   45 days
  observed   mean 52.0, std dev 11.3, median 47, 90th percentile 73, worst 78  (25 receipts, 1 open and overdue)
  method                 safety stock  reorder point  real service
  promised lead time              201          1,384         68.5%
  mean and std dev                536          1,904         89.2%
  full distribution               689          2,057         95.0%
```

"Real service" is the chance that an order placed at that reorder point arrives before the shelf is empty, given the lead times in the receipts.

## Step 1. Measure the lead time you get

The lead time is `receipt_date - order_date`. The promise is `promised_date - order_date`. Both are in `orders_receipts`, and [`history.py`](history.py) reads them with one SQL query.

Two details change the answer:

- **Open orders have no lead time yet.** The query leaves them out, and it counts the ones already past their promise. If that count is high, your measured lead times are too short, because the worst orders have not landed.
- **Demand includes what you failed to ship.** The query adds `units_shorted` to `units_shipped`. Shipments alone look low in the weeks you ran out, which are the weeks that matter.

Here are the three products:

| Product | Supplier behaviour | Promised | Mean received | Std dev |
|---|---|---|---|---|
| Honey | Keeps the promise | 14 days | 14.4 days | 1.4 days |
| Butter | Late by about the same amount every time | 21 days | 26.2 days | 2.1 days |
| Spring roll wrappers | Usually close, sometimes a month late | 45 days | 52.0 days | 11.3 days |

## Step 2. Size the buffer three ways

The solver is in [`safety_stock.py`](safety_stock.py). `d` is mean daily demand, `σd` is its standard deviation, `L` is lead time and `σL` is the standard deviation of lead time. For a 95% service level, `z` is 1.645.

1. **Promised lead time.** `z × σd × √L`. Many planning set-ups use this. It treats the lead time as a constant.
2. **Mean and standard deviation.** `z × √(L × σd² + d² × σL²)`. This is the textbook fix. It uses the lead times you observed.
3. **Full distribution.** The solver takes every observed lead time, works out the chance of running out under each one, and finds the reorder point where the average chance of being covered is 95%.

In all three, the reorder point is `d × L` plus the safety stock.

## Step 3. Read the results

| Product | Real service on the promise | Reorder point on the promise | Reorder point on receipts |
|---|---|---|---|
| Honey | 88.0% | 214 | 229 |
| Butter | 58.3% | 487 | 608 |
| Spring roll wrappers | 68.5% | 1,384 | 2,057 |

**Butter does not have a safety stock problem.** Its reorder point is 121 units too low. The supplier's 5 extra days account for 93 of those units, and variability accounts for 28. Correct the lead time in the master data first. If you only raise safety stock, you hide a wrong number behind a bigger buffer.

**The textbook formula falls short on the wrappers.** It assumes lead times follow a bell curve. These do not: most orders land near day 47 and a few land after day 70. The formula reaches 89%, not 95%. The full distribution needs 153 more units to close that gap.

**Honey is fine either way.** When a supplier keeps the promise, the methods land within 15 units of each other. Spend your time elsewhere.

Across the 96 non-seasonal product and DC pairs, 53 fall more than 5 points short of the 95% target when planned on the promise. The median pair gets 81.3%.

## Step 4. Check the numbers

```bash
uv run pytest
```

[`golden.json`](golden.json) holds the expected answers for all three products. They were worked out from the CSV files with the Python standard library alone, without the solver, so the tests compare two separate calculations. Another test simulates 200,000 orders and checks that the reorder point covers 95% of them.

You can check this case by hand. Demand is 100 a day with a standard deviation of 20. The promise is 16 days, and three orders took 13, 16 and 19 days, so the mean is 16 and the standard deviation is 3.

- Promised lead time: `1.645 × 20 × √16` = 132 units
- Mean and standard deviation: `1.645 × √(16 × 400 + 10,000 × 9)` = 511 units

## Before you use this on your own data

- **Service level here is per order cycle.** It is the chance of getting through one replenishment without running out. It is not fill rate, which is the share of units shipped.
- **The solver assumes you check stock every day.** If you review once a week, add 7 days to every lead time you pass in.
- **The 95% is measured on the same receipts that set the buffer.** With 25 receipts you have seen only a few of the bad ones, so expect the next year to come in somewhat below target for erratic suppliers.
- **Seasonal products need a forecast.** This solver uses average demand over two years, which is wrong at the peak. The summary leaves them out.
- **Daily demand is treated as independent and roughly normal.** For slow movers with many zero days, use a different demand model.
- **Short deliveries are ignored.** An order counts as received on its receipt date, even if some units were missing.

## Try it

1. Open `report.py` and change `EXAMPLES` to `[("NF-CH-014", "BHX")]`. Does Birmingham need a bigger buffer than Rotterdam?
2. Drop the two longest lead times for the wrappers. How far does the reorder point move?
3. Find the product and DC with the lowest real service. Is its supplier erratic, or only slow?

## Next week

Week 2 wraps these functions as typed tools that an agent can call, and adds supplier delay notices.
