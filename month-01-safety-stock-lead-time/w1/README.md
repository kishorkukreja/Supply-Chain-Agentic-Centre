# Your safety stock is sized on a lead time your suppliers don't hit

Month 1, week 1. You need no background in inventory planning.

Prefer Excel? The [Excel version](excel/README.md) does the same sums in a workbook, with no Python.

**The idea.** You buy milk before the fridge is empty. How early you buy depends on how fast you drink it, how long the shop takes to deliver, and how much you mind running out. A company does the same for every product it sells. This tutorial works out how early to buy, and shows what goes wrong when you believe the shop's promised delivery time.

**The company.** Northfield Pantry is a fictional grocery company. It buys chilled spring roll wrappers from Vietnam for its warehouse in Rotterdam. The supplier promises delivery in 45 days. Northfield plans on that promise and believes it will have stock 95 times out of 100. The receipts say 69.

## Words you need

| Word | Meaning |
|---|---|
| **Item** | One product at one warehouse. Wrappers at Rotterdam is an item. |
| **DC** | Distribution centre, a warehouse that ships to customers. RTM is Rotterdam. |
| **Lead time** | Days from placing an order to receiving it. |
| **Demand** | What customers asked for, including what you could not ship. |
| **Demand during lead time** | What customers will ask for while you wait for the delivery. |
| **Safety stock** | Extra stock in case demand is higher or the delivery is later than normal. |
| **Reorder point** | The stock level at which you place the next order. Count stock on the shelf plus stock already on order, minus unfilled customer orders. |
| **Service level** | The chance that a delivery arrives before you run out. |
| **Standard deviation** | How far numbers usually sit from their average. Zero means they never change. |

One sum connects them:

```
reorder point = demand during lead time + safety stock
```

## Run it

From the top of the repo:

```bash
uv sync
uv run python month-01-safety-stock-lead-time/w1/report.py
```

The report prints every number below, under the same step headings. The data is in [`data/`](data) as three CSV files you can open in Excel:

| File | One row per | Used for |
|---|---|---|
| [`sku_master.csv`](data/sku_master.csv) | product | name and unit cost |
| [`outbound_issues.csv`](data/outbound_issues.csv) | item and week | demand |
| [`orders_receipts.csv`](data/orders_receipts.csv) | order placed with a supplier | lead time |

## What Northfield does today

Northfield uses the formula found in many planning systems:

```
safety stock = z × σd × √L
```

Here is each part, with the numbers for wrappers at Rotterdam:

| Part | Meaning | Wrappers |
|---|---|---|
| `z` | How cautious to be. A higher service level needs a higher `z`. For 95% it is 1.645. | 1.645 |
| `σd` | Standard deviation of daily demand. How much a day's sales jump around. | 18.9 units |
| `L` | Lead time in days. Northfield uses the supplier's promise. | 45 days |
| `√L` | Square root of the lead time. Over a long wait, good days and bad days partly cancel out, so the uncertainty grows more slowly than the wait. | 6.71 |

```
safety stock  = 1.645 × 18.9 × 6.71  = 209 units
demand in 45 days = 25.8 × 45        = 1,159 units
reorder point = 1,159 + 209          = 1,368 units
```

You can look up `z` for any service level with `=NORM.S.INV(0.95)` in Excel:

| Service level | 88% | 90% | 92% | 95% | 96% | 97% | 98% |
|---|---|---|---|---|---|---|---|
| `z` | 1.175 | 1.282 | 1.405 | 1.645 | 1.751 | 1.881 | 2.054 |

This set-up has three weak spots:

1. It uses the promised lead time, not the real one.
2. It treats the lead time as fixed. Nothing in the formula covers a late delivery.
3. It gives every item the same 95%, whether the item brings in millions or very little.

The next eight steps fix them.

## Step 1. Classify the items

Items do not all deserve the same attention. Two questions sort them.

**ABC: how much money moves through it?** Multiply a year of demand by unit cost, rank the products from largest to smallest, and add up as you go. Products that make up the first 80% of the total are A, the next 15% are B, and the last 5% are C.

| Class | Products | Share of yearly value |
|---|---|---|
| A | 12 of 40 | 80% |
| B | 13 of 40 | 15% |
| C | 15 of 40 | 5% |

**XYZ: how steady is its demand?** Divide the standard deviation of weekly demand by average weekly demand. Wrappers at Rotterdam sell 180 units a week with a standard deviation of 50, so the answer is 50 ÷ 180 = 0.28.

| Class | Variation | Meaning |
|---|---|---|
| X | up to 0.25 | steady |
| Y | 0.25 to 0.40 | moves around |
| Z | above 0.40 | hard to predict. Here, these are all the seasonal products. |

Put the letters together and each item has a class. We follow three items through the rest of the tutorial:

| Item | Yearly value, all DCs | Variation | Class |
|---|---|---|---|
| Paneer at Rotterdam | $10,377,746 | 0.16 | AX |
| Spring roll wrappers at Rotterdam | $1,639,780 | 0.28 | BY |
| Honey at Rotterdam | $285,249 | 0.20 | CX |

The code is in [`classify.py`](classify.py). The 80% and 95% cut-offs are common practice. The 0.25 and 0.40 cut-offs are our choice for weekly data.

## Step 2. Give each class its own service level

| | X steady | Y moves around | Z hard to predict |
|---|---|---|---|
| **A** high value | 98% | 97% | 95% |
| **B** medium value | 96% | 95% | 92% |
| **C** low value | 92% | 90% | 88% |

Running out of an A item hurts most, so it gets the highest target. Unsteady items need far more stock for each extra point of service, so their targets are a little lower.

So paneer aims for 98%, wrappers for 95% and honey for 92%.

**These targets are a business decision, not a calculation.** Change `SERVICE_TARGET` in `classify.py` to suit your company. Money is also not the only reason to care about an item. If a cheap item stops a customer's whole order, give it a higher target by hand.

## Step 3. Measure demand over 3, 6 and 12 months

Demand is what customers asked for, so add `units_shorted` to `units_shipped`. In the week of 14 December 2026, Rotterdam shipped 0 wrappers and could not fill orders for 276. Shipments say demand was 0. The real answer is 276.

Next, choose how far back to look:

| Item | Last 3 months | Last 6 months | Last 12 months | 3 months against 12 |
|---|---|---|---|---|
| Paneer at Rotterdam | 440.8 a day | 421.0 a day | 413.1 a day | +7% |
| Wrappers at Rotterdam | 26.8 a day | 24.4 a day | 25.8 a day | +4% |
| Honey at Rotterdam | 12.5 a day | 12.1 a day | 12.1 a day | +4% |
| Mince pies at Antwerp | 538.1 a day | 404.0 a day | 373.0 a day | **+44%** |

- **3 months** reacts quickly, but 13 weeks is a small sample and one odd week can move it.
- **12 months** is steadier and covers a full year, but it is slow to notice a real change.
- **6 months** sits between them.

A simple rule: use 12 months, and compare it with the last 3. If they differ by more than 20%, stop and find out why before you trust either. None of Northfield's 96 non-seasonal items crosses that line.

Mince pies do, because they sell before Christmas. An average is the wrong tool for a seasonal product. It needs a forecast, so the later steps leave seasonal products out.

From here on we use 12 months. The code is `demand()` in [`history.py`](history.py).

## Step 4. Measure lead time, then demand during lead time

For each order, the real lead time is `receipt_date - order_date`. The promise is `promised_date - order_date`.

| Item | Promised | Real average | Standard deviation | Worst | What the supplier does |
|---|---|---|---|---|---|
| Paneer | 14 days | 17.0 days | 2.4 days | 22 days | Late by a few days most times |
| Wrappers | 45 days | 52.0 days | 11.3 days | 78 days | Usually close, sometimes a month late |
| Honey | 14 days | 14.4 days | 1.4 days | 17 days | Keeps the promise |

We use all two years of receipts here. Wrappers have only 25, and one year would leave too few to see the late ones. Orders that have not arrived yet are left out, because nobody knows their lead time. The report counts the overdue ones. If you see many, your real lead times are worse than they look.

Now multiply average daily demand by the wait. This is **demand during lead time**, the stock you need just to get through an average wait:

| Item | Daily demand | During the promised wait | During the real average wait | During the worst wait |
|---|---|---|---|---|
| Paneer | 413.1 | 5,783 | 7,009 | 9,088 |
| Wrappers | 25.8 | 1,159 | 1,341 | 2,009 |
| Honey | 12.1 | 169 | 174 | 205 |

Look at wrappers. Northfield reorders at 1,368 units and thinks 209 of them are spare. The real average wait uses up 1,341. The true spare is 27 units, about one day of sales.

## Step 5. Add lead-time risk to the formula

The textbook formula covers both kinds of surprise:

```
safety stock = z × √( L × σd²  +  d² × σL² )
                      demand      lead time
                      surprises   surprises
```

`d` is average daily demand and `σL` is the standard deviation of lead time. `L` is now the real average lead time. For wrappers:

```
demand surprises    = 52.04 × 18.91²         =  18,618
lead-time surprises = 25.76² × 11.33²        =  85,137
safety stock        = 1.645 × √(18,618 + 85,137) = 530 units
```

Late deliveries cause more than four times as much risk as uneven sales. Northfield's formula leaves that part out.

## Step 6. Check the answer against every real delivery

The textbook formula assumes lead times form a bell curve. Wrappers do not. These are the 25 real lead times, in order:

```
43 44 44 44 44 45 45 45 46 46 46 47 47 47 47 48 48 50 51    60 64 71 75 76 78
```

Nineteen land close to the promise and six are very late. An average and a standard deviation cannot describe that shape, so we use all 25 numbers instead:

1. Pick a reorder point.
2. For each of the 25 lead times, work out the chance that the stock lasts.
3. Average the 25 chances. That is the real service level.
4. If it is below the target, pick a higher reorder point and try again.

The computer finds the exact answer, which is 2,020 units. Here is what that does for three of the deliveries:

| Delivery takes | Reorder at 1,368 (today) | Reorder at 2,020 |
|---|---|---|
| 47 days, typical | 89% | 100% |
| 73 days, late | 0% | 79% |
| 78 days, worst | 0% | 52% |

Averaged over all 25 deliveries, 1,368 gives 69.0% and 2,020 gives 95.0%.

The code for Steps 5 and 6 is in [`safety_stock.py`](safety_stock.py).

## Step 7. Compare the three items

| Item | Target | Method | Safety stock | Reorder point | Real service |
|---|---|---|---|---|---|
| **Paneer** (AX) | 98% | Today | 1,055 | 6,838 | 45.5% |
| | | Textbook formula | 2,471 | 9,480 | 97.8% |
| | | Every real delivery | 2,522 | 9,531 | 98.0% |
| **Wrappers** (BY) | 95% | Today | 209 | 1,368 | 69.0% |
| | | Textbook formula | 530 | 1,871 | 89.5% |
| | | Every real delivery | 679 | 2,020 | 95.0% |
| **Honey** (CX) | 92% | Today | 41 | 210 | 88.1% |
| | | Textbook formula | 43 | 216 | 92.0% |
| | | Every real delivery | 43 | 216 | 92.0% |

**Paneer: correct the lead time first.** This is one of Northfield's most valuable products, and today more than half of its deliveries arrive after the stock runs out. The reorder point is 2,693 units too low. Of those, 1,226 come from using 14 days when the real average is 17. If you only raise safety stock, you hide a wrong number behind a bigger buffer.

**Wrappers: the textbook formula is not enough.** It reaches 89.5%, not 95%, because of the six very late deliveries. Using every delivery adds 149 units and closes the gap. It is also worth asking the supplier what happened to those six orders.

**Honey: leave it alone.** The supplier keeps the promise, and today's reorder point is 6 units away from the new one.

## Step 8. See what it costs

Better service needs more stock. This is the safety stock for all 96 non-seasonal items, valued at unit cost:

| Class | Items | Below their target today | Safety stock today | 95% for every item | Different target per class |
|---|---|---|---|---|---|
| A | 30 | 30 | $831,213 | $1,727,868 | $2,081,336 |
| B | 30 | 30 | $195,018 | $393,955 | $402,541 |
| C | 36 | 20 | $56,169 | $92,386 | $72,928 |
| **All** | **96** | **80** | **$1,082,401** | **$2,214,208** | **$2,556,805** |

The last two columns use every real delivery. Class targets move money towards A items and hold less in C items than a flat 95% does. In total they cost more, because A items hold most of the value and their targets went up. If that is too much, lower the A targets, or work with suppliers on lateness. Fewer late deliveries cut the stock you need.

## Do one by hand

Demand is 100 a day with a standard deviation of 20. The promise is 16 days. Three orders took 13, 16 and 19 days, so the average is 16 and the standard deviation is 3. The target is 95%.

- Today's formula: `1.645 × 20 × √16` = 132 units
- Textbook formula: `1.645 × √(16 × 20² + 100² × 3²)` = `1.645 × √96,400` = 511 units

The average lead time equals the promise, and the safety stock still needs to be almost four times larger. That is the effect of deliveries that vary.

## Check the code

```bash
uv run pytest
```

[`golden.json`](golden.json) holds the expected answers for the three items. [`make_golden.py`](make_golden.py) works them out a second way, from the CSV files with only the Python standard library, and shares no code with the solver. The tests fail if the two disagree.

## Before you use this on your own data

- **Service level is not fill rate.** Service level is the chance of getting through one delivery cycle without running out. Fill rate is the share of units you shipped.
- **The solver assumes you check stock every day.** If you review once a week, add 7 days to every lead time you pass in.
- **The past is a small sample.** The service levels are measured on the same receipts that set the buffer. With 25 receipts, expect next year to come in somewhat below target when a supplier is erratic.
- **Seasonal products need a forecast.** See Step 3.
- **Demand is treated as roughly bell-shaped, and each day as independent.** For slow items with many zero days, use a different demand model.
- **Short deliveries are ignored.** An order counts as received on its receipt date, even if some units were missing.

## Try it

1. Change `EXAMPLES` in `report.py` to `[("NF-CH-014", "BHX")]`. Birmingham buys the same wrappers. Does it need a bigger buffer than Rotterdam?
2. Change the `AX` target in `classify.py` from 0.98 to 0.95. How much money does Step 8 release? The tests will now fail for paneer, because its target changed. Put it back when you finish.
3. In `data/orders_receipts.csv`, delete the three slowest wrapper orders for RTM and run the report again. What happens to the reorder point, and would you trust it? To restore the file, run `uv run python -m shared.data.generate_northfield`.

## Next week

Week 2 wraps these functions as typed tools that an agent can call, and adds supplier delay notices.
