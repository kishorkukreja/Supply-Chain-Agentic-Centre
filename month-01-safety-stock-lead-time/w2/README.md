# Your inventory position still counts orders that are already late

Month 1, week 2. You need no background in inventory planning. [Week 1](../w1/README.md) helps, but every term is explained again here.

**The idea.** The fridge is almost empty, and you ordered milk that should have come yesterday. Your shopping app says "milk: 1 on the shelf, 6 on the way", so it sees no problem. You still have one bottle, and no idea when the other six will come. Many inventory systems work like that app. This tutorial works out when late stock is likely to land, and whether the shelf will last until then.

**The company.** Northfield Pantry is a fictional grocery company. On 27 December 2026 its warehouse in Birmingham has 120 spring roll wrappers on the shelf, enough for two and a half days. The system counts 2,820, because 2,700 more are on order. One of those orders is already 12 days late. No new order has been placed since 11 December.

**What is in this tutorial.** There are four parts:

1. **The late order** ([Steps 1 to 5](#step-1-see-what-the-system-sees)). Work out when it is likely to arrive, and whether the shelf will last until then.
2. **The short delivery** ([Step 6](#step-6-the-delivery-arrived-part-of-it-didnt)). What to do when an order arrives with part of it missing.
3. **The tools** ([Step 7](#step-7-turn-the-sums-into-tools)). Turn the sums into three tools that a program or an AI model can call.
4. **A real event** ([Step 8](#step-8-try-it-on-a-real-event-the-rotterdam-port-delays)). Test the open orders against the port delays at Rotterdam in December 2026. The delay comes from a published report, not a live feed.

At the end, [Step 9](#step-9-would-this-have-worked-last-year) checks the late-order estimates against a year of past orders.

![Bar showing an inventory position of 2,820 units. Only 120 are on the shelf. 2,700 are on order. The position is above the estimated reorder point of 2,656, so no new order looks due.](images/position.png)

## Words you need

| Word | Meaning |
|---|---|
| **Item** | One product at one warehouse. Wrappers at Birmingham is an item. |
| **DC** | Distribution centre, a warehouse that ships to customers. BHX is Birmingham, RTM is Rotterdam. |
| **On hand** | Units on the shelf now. |
| **On order** | Units you ordered that have not arrived. |
| **Inventory position** | On hand plus on order, minus unfilled customer orders. |
| **Reorder point** | The inventory position at which you place the next order. |
| **Lead time** | Days from placing an order to receiving it. |
| **Late order** | An order past its promised date that has still not arrived. |
| **Projected cover** | How long your stock will last, set against when more will arrive. |
| **Service target** | The chance you want of not running out before the delivery. |
| **Class** | A group of similar items, written as two letters. A to C is how much money the item brings in, and X to Z is how steady its demand is. Week 1 set a service target for each class. |
| **Tool** | A function with a name, a description and checked inputs, so that a program or an AI model can call it safely. |

Northfield does not keep unfilled customer orders for later. A sale it cannot fill is lost. So here, position is simply on hand plus on order.

## Run it

From the top of the repo:

```bash
uv sync
uv run python month-01-safety-stock-lead-time/w2/report.py
```

If `uv` or the repo is new to you, do [Start here](../../README.md#start-here) first. You need no API key.

The report prints most of the numbers below, under the same step headings. The data is in [`data/`](data) as four CSV files you can open in Excel:

| File | One row per | Used for |
|---|---|---|
| [`orders_receipts.csv`](data/orders_receipts.csv) | order placed with a supplier | open orders, late orders and past lead times |
| [`inventory_snapshots.csv`](data/inventory_snapshots.csv) | item and week | units on the shelf |
| [`outbound_issues.csv`](data/outbound_issues.csv) | item and week | demand |
| [`sku_master.csv`](data/sku_master.csv) | product | name, category and unit cost |

An open order has an empty `receipt_date`.

## Step 1. See what the system sees

| Wrappers at Birmingham | Units |
|---|---|
| On hand | 120 |
| On order | 2,700 |
| **Inventory position** | **2,820** |
| Reorder point (our estimate) | 2,656 |

The position is above our estimate, so no new order looks due. The data agrees: the last order was placed on 11 December.

**Why "our estimate"?** The data does not say which reorder point the system has stored. We work it out from the last 12 months of sales and the promised lead time, with the common formula from Week 1. The stored number can differ, because it may have been set with older sales figures. If your system shows its reorder point, use that one.

Now look only at the shelf. Customers ask for about 47 wrappers a day:

```
days on the shelf = 120 ÷ 47.1 = 2.5 days
```

The position answers one question: **have we ordered enough?** It does not answer the other one: **will it get here in time?** A unit arriving tomorrow and a unit arriving in six weeks count the same.

## Step 2. Open up the "on order" number

The 2,700 units are three orders of 900:

| Order | Ordered | Promised | Days waited | Days late |
|---|---|---|---|---|
| PO-CH-014-BHX-030 | 28 Oct | 15 Dec | 60 | **12** |
| PO-CH-014-BHX-031 | 19 Nov | 6 Jan | 38 | not late yet |
| PO-CH-014-BHX-032 | 11 Dec | 28 Jan | 16 | not late yet |

Across all products, Northfield has 159 open orders, and 19 are past their promised date.

**Do not fix this by taking the late order out of the position.** It is tempting. The position would fall to 1,920, far below our estimate, so the system would probably order 900 more. Going by past orders, those would take at least 46 days, so they would not help this week. When the late order does arrive, you would hold 900 units more than your own rule asked for. If you need more stock, raise the reorder point, as in Week 1. This one is too low, as exercise 3 shows. But do not hide an order. The late order still belongs in the position. What is missing is a date.

## Step 3. Work out how much longer the late order will take

Many planning systems treat an overdue order as if it will arrive today or tomorrow. The supplier's own past gives a better guess.

This order has already waited 60 days. So ignore every past order that arrived within 60 days, because this one is no longer like them. Of 29 past orders, 8 took longer than 60 days:

![Dot chart of 29 past wrapper orders. Twenty-one took 46 to 54 days. Eight took 71 to 86 days, which is 11 to 26 days after day 60.](images/remaining-wait.png)

| Past order took (days) | 71 | 71 | 75 | 76 | 78 | 80 | 82 | 86 |
|---|---|---|---|---|---|---|---|---|
| Minus 60 already waited | 11 | 11 | 15 | 16 | 18 | 20 | 22 | 26 |

```
expected wait = (11 + 11 + 15 + 16 + 18 + 20 + 22 + 26) ÷ 8 = 17.4 days
```

The order is 12 days late, and it is likely to need about 17 days more. When a supplier is usually a little late and sometimes very late, an order that has missed its date by a lot is probably one of the very late ones.

If no past order took this long, the tool gives no date. Eight past orders is a small group, so treat 17 as a guide, and ask the supplier.

The code is `remaining_waits` in [`cover.py`](cover.py).

## Step 4. Will the shelf last until something arrives?

Any of the three orders could land first. The late one needs about 17 days, but the second order may well overtake it, so the first arrival is likely to be sooner. The tool works out the remaining wait for each one, as in Step 3, and then the chance of each possible first arrival day.

![Chart of days from today. The shelf is empty after about 2.5 days. The first delivery lands on day 8 at the earliest and day 12.6 on average.](images/first-arrival.png)

For each of those days, it asks the Week 1 question: what is the chance that demand stays within the 120 units on the shelf?

| First order lands in | Chance of that | Chance the shelf lasts |
|---|---|---|
| 8 days | 3% | 0.4% |
| 9 days | 17% | 0.2% |
| 10 days | 14% | 0.1% |
| 11 days | 29% | 0.0% |
| 12 to 26 days | 36% | 0.0% |

Multiply across each row and add up the results. The first arrival is about 12.6 days away on average, and the shelf has a **0.1%** chance of lasting until then. The target for this item is 95%.

The inventory position shows none of this.

## Step 5. Check every item with a late order

Two of the 19 late orders are for seasonal products. Their demand moves too much for a yearly average, so they need a forecast and we leave them out. That leaves 17 items, each with one late order.

We ask twice. First, "what if the late order lands tomorrow?", which is what an overdue date suggests. Then with the real history:

![Three rows of dots. 17 items have a late order. 13 look safe if it lands tomorrow. 10 of those 13 are really at risk.](images/hidden-risk.png)

| | Items |
|---|---|
| Have a late order | 17 |
| Look safe if it lands tomorrow | 13 |
| **Of those 13, really at risk** | **10** |

Some of the ten:

| Item | On hand | Target | If it lands tomorrow | Average first arrival | Real chance |
|---|---|---|---|---|---|
| Chickpeas at Rotterdam | 222 | 97% | 100% | 7.4 days | 43% |
| Butter at Birmingham | 86 | 92% | 100% | 3.5 days | 59% |
| Basmati rice at Rotterdam | 197 | 96% | 100% | 8.8 days | 60% |
| Wrappers at Rotterdam | 632 | 95% | 100% | 13.9 days | 90% |

The first arrival is an average, not the most likely day. For chickpeas, past orders like this one took 1 to 3 more days, or 12 to 14, and rarely 7. That split is why the chance is close to a half.

Three items are fine. Butter at Rotterdam is 5 days late, but its supplier has never been more than 9 days late. The order should land in about 2 days, and there are almost 7 days on the shelf. A late order is a reason to check, not always a reason to act. The other four already have an empty shelf.

Late orders are not the only cause. Across all 96 non-seasonal items, 64 are at risk today. The main reason is that the reorder points are too low. A shelf is also naturally low just before a delivery, so a few items can be at risk even with a good reorder point. (Week 1 counted 80 items below target. It judged the reorder point. Here we judge today's shelf.)

**What to do about an item at risk**, roughly in this order:

1. Ask the supplier for a real date, and use it instead of the estimate.
2. Look for the same product at another DC.
3. Compare the cost of a faster shipment with the sales you would lose.
4. Tell customers early.
5. Fix the reorder point, using Week 1, so that it happens less often.

## Step 6. The delivery arrived. Part of it didn't

A late order is easy to notice. A short one is not: the order is marked as received, and a few boxes are missing.

Of Northfield's 3,594 deliveries, 290 came with units missing. When that happens, 8.6% of the order is missing on average.

Take basmati rice at Rotterdam. One delivery, on 18 November, brought 797 units against 880 ordered. The missing 83 units are about two days of sales. If someone had booked in 880, the system would now show 280 on the shelf where there are 197.

Two checks help:

- **Book what you counted, not what you ordered.** Then the position corrects itself.
- **Look at the share that arrives.** Over all deliveries, 99.3% of the units Northfield ordered arrived, so there is no case for ordering extra everywhere. The `lead_time` tool gives this share for each item, so you can find the ones where it matters.

Short deliveries are not later than others here. 57% of them were late, against 55% of all deliveries.

## Step 7. Turn the sums into tools

You could stop at the report. But a planner has questions the report did not expect: what about chickpeas in Memphis? What if the ship takes three more days? In Week 3 an AI agent will answer questions like these. It must not do the arithmetic itself, because language models can get sums wrong and still sound sure.

So we give it three tools. The model picks the tool and explains the answer. Python does the sums.

![Flow from top to bottom. A planner asks a question, the AI model picks a tool, the tool checks the request, Python does the sums, and the model explains the answer.](images/tool-flow.png)

| Tool | You give it | It tells you |
|---|---|---|
| `lead_time` | item | promised and real lead time, worst case, and how often deliveries come short |
| `safety_stock` | item, and a service level if you want | class, target, an estimate of today's reorder point, and the better one |
| `projected_cover` | item, and extra days if you want | position, each open order, average first arrival and the chance the shelf lasts |

You can call them yourself:

```bash
uv run python month-01-safety-stock-lead-time/w2/inventory_tools.py projected_cover '{"sku_id": "NF-CH-014", "dc": "BHX"}'
```

That works on Mac, Linux and PowerShell 7.3 or later. On other Windows set-ups, change the last part:

- Windows PowerShell 5.1: `'{\"sku_id\": \"NF-CH-014\", \"dc\": \"BHX\"}'`
- Command Prompt: `"{\"sku_id\": \"NF-CH-014\", \"dc\": \"BHX\"}"`

Part of the answer:

```json
{
  "on_hand_units": 120,
  "inventory_position_units": 2820,
  "todays_reorder_point_units": 2656,
  "first_arrival_days": 12.607758620689655,
  "chance_of_lasting": 0.0005921508347699251,
  "service_target": 0.95,
  "status": "at risk"
}
```

`status` is one of four plain answers: `ok`, `at risk`, `nothing on order`, or `no forecast` when every open order is older than any past delivery.

### What "typed" means

Each tool says exactly what it accepts and returns. Here is the input for `projected_cover`:

```python
class ItemQuery(Model):
    sku_id: str = Field(description="Product code, for example NF-CH-014")
    dc: str = Field(description="Distribution centre code, for example BHX")


class CoverQuery(ItemQuery):
    extra_days: float = Field(
        0, ge=0, description="What if every open order takes this many days longer"
    )
```

`str` means text, `float` means a number, and `ge=0` means zero or more. The library [Pydantic](https://docs.pydantic.dev/) checks every call against this before any sum runs. The code in the repo has one more check, against infinite numbers.

This matters because an AI model can send a wrong code or invent an option. A typed tool refuses, and says what to do next:

```
No item NF-CH-014 at LHR. It is stocked at ANR, BHX, RTM.
```

The model can read that and try again. Without the check, it might get an empty answer and report that there is no stock.

Run `inventory_tools.py` with nothing after it to see the descriptions an AI model will receive. The same text helps a person, too.

## Step 8. Try it on a real event: the Rotterdam port delays

Every number so far was invented. This part uses one real fact.

In December 2026, ports in North Europe were congested. Flexport, a freight company, [reported](https://www.flexport.com/blog/north-europe-uk-port-congestion-dec-2026/) that on 11 December barge and feeder connections out of Rotterdam were running **24 to 72 hours late**. A feeder is a small ship that carries containers on from a big port. Flexport expected congestion across the region to last into January 2027. It gave several causes, including ships arriving in bunches and a pipeline fire at Rotterdam on 6 December.

What if Northfield's orders were held up by the same 1 to 3 days? Five products have open orders coming to Rotterdam from Vietnam or India. We assume those travel by sea. The `extra_days` option adds the delay to each open order:

| Item at Rotterdam | On hand | Target | No extra delay | 1 day | 3 days |
|---|---|---|---|---|---|
| Basmati rice | 197 | 96% | 60% | 49% | **19%** |
| Tofu | 287 | 92% | 75% | 65% | **43%** |
| Curry paste | 10,619 | 98% | 54% | 51% | 42% |
| Peanut butter | 1,327 | 95% | 61% | 58% | 50% |
| Wrappers | 632 | 95% | 90% | 89% | 84% |

![Chance that the shelf lasts, without a delay and with 3 more days. Basmati rice 60% to 19%, tofu 75% to 43%, curry paste 54% to 42%, peanut butter 61% to 50%, wrappers 90% to 84%.](images/port-delay.png)

All five were below target before the delay. What the test changes is the order of the work. Three days cost basmati rice and tofu the most, so call those suppliers first. Wrappers barely move.

**Read this as a "what if", not a forecast.** The report is about barges and feeders leaving Rotterdam. It does not say how late a container for a warehouse in the city would be. Some normal port delay is also already in Northfield's past lead times, so adding 3 days may count part of it twice.

The same report says that ships are arriving in bunches partly because the shorter Suez route is back. About two-thirds of Asia to Europe capacity uses it again, which saves roughly 10 to 14 days. So news can pull both ways, and past lead times can be too long as well as too short.

The notice is one row in [`port_notices.csv`](port_notices.csv), with its date and link. To test another event, read the source and add a row in a text editor. Write the date as 2026-12-11, and use a Northfield DC code. The report tests orders from the countries in `BY_SEA` in [`port_notices.py`](port_notices.py).


## Step 9. Would this have worked last year?

An estimate is only useful if it is close. So we go back to each of 52 Sundays, use only what Northfield knew that night, estimate the wait for every late order, and compare it with what happened.

| 568 checks on 364 late orders | Days |
|---|---|
| Average wait we estimated | 8.4 |
| Average wait that happened | 8.3 |
| Average miss, using past orders | **4.2** |
| Average miss, assuming "tomorrow" | 7.3 |

On average the estimate is right. For a single order it still misses by about 4 days, which is why the tool gives a chance and not a date.

In 24 more cases, no past order had taken that long, so there was no estimate. The code is in [`backtest.py`](backtest.py).

This tests the wait from Step 3, not the chance from Step 4. It leaves out seasonal items, items with fewer than 10 receipts at the time, and orders that have still not arrived. An order that stayed late for several Sundays is counted each time.

The data is also friendly: Northfield's suppliers behave the same way all year. Run the test on your own orders before you trust the method.

## Do one by hand

Past orders took 10, 12, 14 and 16 days. Today's order has waited 11 days.

- The past orders that took longer than 11 days are 12, 14 and 16.
- Minus the 11 days already waited, that leaves 1, 3 and 5 days.
- The expected wait is (1 + 3 + 5) ÷ 3 = **3 days**.

You have 200 units and sell 100 a day, so the shelf lasts 2 days. That is enough in one case out of three.

## Check the code

```bash
uv run pytest
```

[`golden.json`](golden.json) holds the expected answers for three items. [`make_golden.py`](make_golden.py) works them out a second way, from the CSV files with only the Python standard library, by listing every combination of arrivals. The tests fail if the two disagree.

## Before you use this on your own data

- **A date from the supplier beats this estimate.** Use the tool for orders where nobody has given you one.
- **Orders are treated as independent.** If one problem holds up several orders, such as a closed port, the first arrival will be later than the tool says.
- **It looks at the first arrival only.** It does not check whether that delivery is big enough to last until the next one.
- **You need history.** The tool refuses an item with fewer than 10 receipts.
- **Orders that are still open are not in the history.** The slowest ones are missing, so waits may be a little longer than they look.
- **Stock set aside for customers still counts as on hand.** The snapshots have an `allocated` column. We do not subtract it, because those units leave as part of the demand we already count.
- **"Today" is the end of the latest week in `inventory_snapshots.csv`.** The tools read it from the file, so export all your tables on the same day.
- **The stock count is weekly.** If your system updates every hour, use that instead.

## Try it

1. Ask `projected_cover` about chickpeas in Memphis: `NF-AM-002` at `MEM`. Would you act today?
2. Add `"extra_days": 5` to the same question. How much does the chance fall?
3. Ask `safety_stock` about wrappers at Birmingham. How far is the estimate of today's reorder point from the better one?
4. Send a mistake on purpose, such as `"extra_days": -1`. Is the answer clear enough for a colleague to fix it?

## Next week

Week 3 gives these tools to an AI agent. It chooses which one to call, explains the answer, and is not allowed to do the sums.
