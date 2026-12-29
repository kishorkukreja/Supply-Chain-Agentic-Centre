# Safety stock in Excel: where the spreadsheet formula breaks

Month 1, week 1 add-on. You need Excel 2010 or later. You do not need Python.

**The idea.** [Week 1](../README.md) sized the buffer for a fictional grocery company, Northfield Pantry, in Python. This workbook does the same sums in Excel, one step at a time, so you can click on any number and see how it was made. It also answers a question many planners have: when is the spreadsheet formula good enough?

**The answer.** We ran the textbook formula on 96 items. It gets 67 of them within one point of their service target. The other 29 fall further short, and all 29 have suppliers whose delivery times vary a lot.

## Open it

Download [`safety-stock.xlsx`](safety-stock.xlsx) and open the **Calculator** tab. If Excel shows a yellow bar at the top, click **Enable Editing**. The workbook has no macros.

![The Calculator tab, showing spring roll wrappers at Rotterdam](calculator.png)

Yellow cells are yours to change. Everything else is a formula or data.

## Words you need

| Word | Meaning |
|---|---|
| **Item** | One product at one warehouse. |
| **Wait** | Days from placing an order to receiving it. Planners call it lead time. |
| **Demand** | What customers asked for, including what you could not ship. |
| **Safety stock** | Extra stock in case demand is higher or the delivery is later than normal. |
| **Reorder point** | The stock level at which you place the next order. Count stock on the shelf plus stock already on order, minus unfilled customer orders. |
| **Service level** | The chance that a delivery arrives before you run out. |
| **Standard deviation** | How far numbers usually sit from their average. Zero means they never change. |

## Step 1. Follow one item down the page

The Calculator starts on spring roll wrappers at Rotterdam. Read it from top to bottom:

| Step on the tab | What it finds | Wrappers |
|---|---|---|
| 1. Classify the item | How much money it moves, and how steady its demand is | BY: medium value, moves around |
| 2. Choose the service level | The target for that class | 95% |
| 3. Measure demand | Units a day over the last 3, 6 and 12 months | 26.8, 24.4 and 25.8 |
| 4. Measure the wait | The promise, and what really happened | 45 days promised, 52 on average, 78 at worst |
| 4. Demand during the wait | Units you sell while you wait | 1,159 in the promised wait, 1,341 in the average wait |

The Formula column shows each sum in words, such as `daily_demand*average_wait`. The names stand for cells on the same tab. For example, `daily_demand` is the cell next to "Units a day, last 12 months".

## Step 2. Compare four ways to size the buffer

Step 5 on the tab puts four methods side by side. "Real service" is the service level each one would give, averaged over the 25 deliveries this supplier has made.

| Method | Formula | Safety stock | Reorder point | Real service |
|---|---|---|---|---|
| 1. Promised wait (today) | `z × σd × √promise` | 209 | 1,368 | 69.0% |
| 2. Real average wait only | `z × σd × √average` | 225 | 1,566 | 79.3% |
| 3. Textbook formula | `z × √(average × σd² + d² × σL²)` | 530 | 1,871 | 89.5% |
| 4. Every real delivery | no formula, see Step 4 | 679 | 2,020 | 95.0% |

`z` sets how cautious to be and is 1.645 for 95%. `d` is units sold a day, `σd` is its standard deviation, and `σL` is the standard deviation of the wait.

**Method 2 is the common failure.** Someone notices that deliveries take 52 days, not 45, and types 52 into the old formula. The safety stock rises by only 16 units. The formula still assumes that every delivery takes exactly 52 days, so it holds nothing for the ones that take 75.

## Step 3. See why the textbook formula falls short

Open the **Deliveries** tab. Each row is one real delivery, quickest first, with the chance that the stock lasts until it arrives.

Nineteen wrapper deliveries came within 6 days of the promise. The other six came 15 to 33 days late. Nothing came in between, so there are two groups with a gap.

The textbook formula sees only an average and a standard deviation. It assumes the waits form a bell curve, with most of them near 52 days. Only one wrapper delivery took between 51 and 59 days. With the textbook reorder point, the chance of lasting through the slowest delivery is 20%.

## Step 4. Find the number no formula gives you

You can test any reorder point. For each past delivery, `NORM.DIST` gives the chance that the stock lasts. Average those chances and you have the real service. What you cannot do is turn that sum around and solve it for the reorder point.

So you search. There are two ways to do it in the workbook.

**Let Excel search.** On the Calculator tab, go to Step 6, "Try your own reorder point".

1. Click the cell next to "Real service it gives".
2. Choose **Data**, then **What-If Analysis**, then **Goal Seek**.
3. In "To value", type `0.95`.
4. In "By changing cell", click the yellow cell next to "Reorder point to test".
5. Click **OK**. The answer should land close to 2,020. Goal Seek stops when it is near enough, so it may be a few units out.

**Watch the search happen.** The **Search** tab does it with ordinary formulas. It takes a low and a high guess, tries the middle, and keeps the half that holds the answer. After 30 halvings the answer is exact to well below one unit. It updates by itself when you pick another item.

## Step 5. Check all 96 items

Open the **All items** tab. It runs the first three methods on every non-seasonal item. An item counts as a miss when its real service is more than one percentage point below its target.

| Method | Items that miss their target |
|---|---|
| 1. Promised wait (today) | 76 of 96 |
| 2. Real average wait only | 87 of 96 |
| 3. Textbook formula | 29 of 96 |

Method 2 misses more items than today's method does. Today every item aims for 95%. Method 2 aims for each class's own target, which is lower for C items, and it still holds nothing for late deliveries.

Now look at the column "Std dev of wait":

| Standard deviation of the wait | Items | Textbook formula misses |
|---|---|---|
| Below 3 days | 66 | 0 |
| Above 4 days | 30 | 29 |

No item falls between 3 and 4. Your own cut-off will differ, because this is invented data with a clear split between steady and erratic suppliers. The habit carries over: check how much the wait varies before you trust the formula.

## Excel or Python?

| Job | Use |
|---|---|
| Explain the numbers to someone, or check one item | Excel |
| Many items with steady suppliers | Excel, with the textbook formula |
| Items with erratic suppliers | Excel for a few items, using the Search tab. Python for many. |
| The same job every week | Python |

Excel can get the right answer. The trouble is scale. Method 4 needs one search for each item, so 96 items need 96 searches. The [Week 1 solver](../safety_stock.py) runs them all in one go. The "Python: reorder point" column on the All items tab holds its answers for comparison. Those are plain numbers, so they do not change when you change a yellow cell.

## Six slips to avoid

The **Mistakes** tab shows the first five on whichever item you pick. For wrappers, with the correct textbook formula at 1,871 units and 89.5%:

| Slip | Reorder point | Real service |
|---|---|---|
| Using the average wait and ignoring how much it varies | 1,566 | 79.3% |
| Using the promised wait | 1,368 | 69.0% |
| Deleting the 3 slowest deliveries as outliers | 1,627 | 81.2% |
| Using shipments instead of demand | 1,671 | 82.5% |
| Dividing the weekly standard deviation by 7 instead of √7 | 1,828 | 87.9% |

The sixth is an order that has not arrived yet. Its receipt date is empty, and Excel reads empty as zero. Receipt date minus order date then gives about -46,000 days, and one such row wrecks the average. Leave the wait blank for open orders.

## Use your own numbers

1. Open the **My item** tab. It holds Birmingham's spring roll wrappers as an example. Clear the yellow cells.
2. Paste up to 52 weeks of shipped and shorted units, oldest week first. Type 0 for weeks with none.
3. Paste up to 60 orders. Put the received ones first and the open ones last.
4. Type the service level you want.
5. Check that "Check your data" says **Ready**. If not, it tells you what to fix.
6. On the Calculator tab, pick **My own item** from the drop-down.

The "Orders open and overdue" line compares your promised dates with "Data runs up to" on the Classes tab. Set that to today's date.

## Try it

1. Pick **Paneer, Rotterdam**. Which method first gets close to 98%, and why does the textbook formula work here?
2. Go back to wrappers and type 98% in "Your own level". How many extra units does the last 3% of service cost?
3. Pick **Honey, Rotterdam**. Would you change anything?

<details>
<summary>Answers</summary>

1. The textbook formula reaches 97.8%. Paneer is late by a few days most times, with a standard deviation of only 2.4 days, so its waits do look like a bell curve.
2. The reorder point goes from 2,020 to 2,136, so 116 more units.
3. No. Today's reorder point is 210 and the best answer is 216. The supplier keeps the promise.

</details>

## Before you rely on it

- The workbook holds the last 52 weeks of demand and two years of orders. The full tables are in [`../data`](../data).
- Seasonal products are left out of the sizing, because they need a forecast. They still count when products are ranked A, B or C.
- It assumes you check stock every day. If you check once a week, add 7 days to every wait. This workbook does not do that for you.
- The other limits are the same as in [Week 1](../README.md#before-you-use-this-on-your-own-data).

## For Python users

[`build_workbook.py`](build_workbook.py) writes the workbook. [`test_workbook.py`](test_workbook.py) compares the saved numbers with the Week 1 golden numbers and with the Python solver for all 96 items. After you rebuild, open the file in Excel and save it once, so that the results are stored before you run the tests.

```bash
uv run python month-01-safety-stock-lead-time/w1/excel/build_workbook.py
uv run pytest
```
