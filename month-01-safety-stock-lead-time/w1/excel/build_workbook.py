"""Build safety-stock.xlsx. Every number in it is a live formula, apart from the raw data,
the yellow input cells and one column of Python answers on the "All items" tab.

Run:  uv run python month-01-safety-stock-lead-time/w1/excel/build_workbook.py

openpyxl writes formulas without their results. Open the new file in Excel and save it once,
or the tests (which read the saved results) will fail.
"""

from pathlib import Path

from classify import A_SHARE, B_SHARE, SERVICE_TARGET, X_MAX, Y_MAX, classify
from history import demand, lead_times
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from safety_stock import buffer_from_distribution

from shared.data.generate_northfield import AS_OF, POLICY_SERVICE_LEVEL
from shared.utils.loaders import connect

HERE = Path(__file__).parent
OUTPUT = HERE / "safety-stock.xlsx"
DC_NAME = {
    "RTM": "Rotterdam", "ANR": "Antwerp", "BHX": "Birmingham",
    "WAW": "Warsaw", "MEM": "Memphis", "DFW": "Dallas",
}  # fmt: skip
START_ITEM = "Spring roll wrappers, Rotterdam"
OWN = "My own item"
OWN_EXAMPLE = ("NF-CH-014", "BHX")  # fills the "My item" tab until the reader types over it
MAX_OWN_WEEKS, MAX_WAITS = 52, 60
HALVINGS = 30

NAVY, GREY, YELLOW, PALE = "1F3A5F", "666666", "FFF2B3", "EAF0F7"
UNITS, UNITS1, DAYS, PCT, PCT1 = "#,##0", "#,##0.0", "0.0", "0%", "0.0%"
MONEY, DATE = "$#,##0", "yyyy-mm-dd"
LINE = Border(bottom=Side(style="thin", color="D5DBE3"))


def put(ws, ref, value, fmt=None, *, bold=False, color="000000", size=10, fill=None, wrap=False):
    cell = ws[ref]
    cell.value = value
    cell.font = Font(name="Arial", size=size, bold=bold, color=color)
    is_text = isinstance(value, str) and not value.startswith("=")
    cell.alignment = Alignment(
        vertical="center",
        wrap_text=wrap,
        horizontal="left" if wrap or is_text else None,
        indent=1 if wrap else 0,
    )
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    return cell


def title(ws, text, subtitle):
    ws.sheet_view.showGridLines = False
    put(ws, "A1", text, bold=True, size=16, color=NAVY)
    put(ws, "A2", subtitle, color=GREY)


def header(ws, row, labels, first_col=1):
    for i, label in enumerate(labels):
        ref = f"{get_column_letter(first_col + i)}{row}"
        put(ws, ref, label, bold=True, color="FFFFFF", fill=NAVY, wrap=True)
        ws[ref].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 42


def widths(ws, *sizes):
    for i, size in enumerate(sizes, 1):
        ws.column_dimensions[get_column_letter(i)].width = size


def as_text(formula):
    """The formula as Excel shows it, for the 'Formula' column."""
    return formula.replace("_xlfn.", "").lstrip("=")


def build():
    con = connect(HERE.parent / "data")
    items = classify(con)
    label = {k: f"{i.sku_name}, {DC_NAME[i.location_id]}" for k, i in items.items()}
    sized = sorted((k for k, i in items.items() if i.category != "seasonal"), key=label.get)

    wb = Workbook()
    names = ["Start here", "Calculator", "Deliveries", "Search", "Mistakes", "All items",
             "Classes", "My item", "Demand data", "Order data", "Item list"]  # fmt: skip
    sheets = {n: wb.active if i == 0 else wb.create_sheet() for i, n in enumerate(names)}
    for name, ws in sheets.items():
        ws.title = name

    def name(key, formula):
        wb.defined_names[key] = DefinedName(key, attr_text=formula.lstrip("="))

    demand_rows = add_demand_data(sheets["Demand data"], con, label)
    order_rows = add_order_data(sheets["Order data"], con, label, sized)
    add_classes(sheets["Classes"], con, demand_rows, name)
    add_item_list(sheets["Item list"], [label[k] for k in sized])
    add_my_item(sheets["My item"], con)
    add_all_items(sheets["All items"], con, items, label, sized, demand_rows, order_rows)
    add_calculator(sheets["Calculator"], len(sized), demand_rows, order_rows, name)
    add_deliveries(sheets["Deliveries"])
    add_search(sheets["Search"])
    add_mistakes(sheets["Mistakes"])
    add_start(sheets["Start here"])

    for n in ("Calculator", "My item", "Classes"):
        sheets[n].sheet_properties.tabColor = "F2C230"
    for ws in wb:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    wb.calculation.fullCalcOnLoad = True
    return wb


def main():
    build().save(OUTPUT)
    print(f"Wrote {OUTPUT.name}. Open it in Excel and save it once to store the results.")


# --- Raw data -------------------------------------------------------------------------------


def add_demand_data(ws, con, label):
    title(ws, "Demand data", "The last 52 weeks, copied from data/outbound_issues.csv. "
          "Demand = shipped + shorted, because a customer you could not serve still wanted it.")  # fmt: skip
    header(
        ws, 4, ["Item", "SKU", "DC", "Week starting", "Units shipped", "Units shorted", "Demand"]
    )
    rows = con.execute(
        """SELECT sku_id, location_id, week_start, units_shipped, units_shorted
           FROM outbound_issues
           WHERE week_start > (SELECT max(week_start) - 364 FROM outbound_issues)"""
    ).fetchall()
    rows.sort(key=lambda r: (label[r[0], r[1]], r[2]))
    for n, (sku, dc, week, shipped, shorted) in enumerate(rows, 5):
        ws.append([label[sku, dc], sku, dc, week, shipped, shorted, f"=E{n}+F{n}"])
        ws[f"D{n}"].number_format = DATE
    widths(ws, 34, 13, 8, 14, 14, 14, 12)
    ws.freeze_panes = "A5"
    return 5, 4 + len(rows)


def add_order_data(ws, con, label, sized):
    title(ws, "Order data", "Two years of orders, copied from data/orders_receipts.csv, without "
          "seasonal products. Orders that have not arrived sit last for each item, with no real wait.")  # fmt: skip
    header(ws, 4, ["Item", "Order", "Order date", "Promised date", "Receipt date",
                   "Promised wait (days)", "Real wait (days)"])  # fmt: skip
    rows = con.execute(
        "SELECT sku_id, dest, po_id, order_date, promised_date, receipt_date FROM orders_receipts"
    ).fetchall()
    rows = [r for r in rows if (r[0], r[1]) in set(sized)]
    rows.sort(key=lambda r: (label[r[0], r[1]], r[5] is None, r[2]))
    for n, (sku, dc, po, ordered, promised, received) in enumerate(rows, 5):
        ws.append([label[sku, dc], po, ordered, promised, received,
                   f"=D{n}-C{n}", f'=IF(E{n}="","",E{n}-C{n})'])  # fmt: skip
        for col in "CDE":
            ws[f"{col}{n}"].number_format = DATE
        for col in "FG":
            ws[f"{col}{n}"].number_format = "0"
    widths(ws, 34, 20, 13, 14, 13, 14, 12)
    ws.freeze_panes = "A5"
    return 5, 4 + len(rows)


def add_item_list(ws, labels):
    title(ws, "Item list", "Feeds the drop-down on the Calculator tab. Nothing to change here.")
    for n, text in enumerate([OWN, *labels], 4):
        put(ws, f"A{n}", text)
    widths(ws, 40)


# --- Settings -------------------------------------------------------------------------------


def add_classes(ws, con, demand_rows, name):
    title(ws, "Classes and service levels",
          "Yellow cells are business choices. Change them and the whole workbook follows.")  # fmt: skip
    put(ws, "A4", "Service level for each class", bold=True, color=NAVY, size=12)
    header(ws, 5, ["Value of the product", "X  steady", "Y  moves around", "Z  hard to predict"])
    for row, (abc, text) in enumerate(zip("ABC", ("A  high", "B  medium", "C  low")), 6):
        put(ws, f"A{row}", text)
        for col, xyz in zip("BCD", "XYZ"):
            put(ws, f"{col}{row}", SERVICE_TARGET[abc + xyz], PCT, color="0000FF", fill=YELLOW)
    settings = [
        ("A products make up the first", A_SHARE, PCT, "a_share", "of yearly value"),
        ("A and B products make up the first", B_SHARE, PCT, "b_share", "of yearly value"),
        ("X means variation up to", X_MAX, "0.00", "x_max", "weekly std dev / weekly average"),
        ("Y means variation up to", Y_MAX, "0.00", "y_max", "anything above is Z"),
        ("Service level Northfield uses today", POLICY_SERVICE_LEVEL, PCT, "todays_level",
         "the same for every item"),
        ("Data runs up to", AS_OF, DATE, "data_date", "orders promised before this are overdue"),
        ("How far below target counts as a miss", 0.01, PCT, "miss_margin",
         "one percentage point, used on All items"),
    ]  # fmt: skip
    put(ws, "F4", "Other settings", bold=True, color=NAVY, size=12)
    for row, (text, value, fmt, key, note) in enumerate(settings, 5):
        put(ws, f"F{row}", text)
        put(ws, f"G{row}", value, fmt, color="0000FF", fill=YELLOW)
        put(ws, f"H{row}", note, color=GREY, wrap=True)
        name(key, f"Classes!$G${row}")

    put(ws, "A13", "The 40 products, largest yearly value first", bold=True, color=NAVY, size=12)
    header(ws, 14, ["Product", "SKU", "Unit cost", "Units a year, all DCs", "Yearly value",
                    "Share held by larger products", "Class"])  # fmt: skip
    value = {i.sku_id: i for i in classify(con).values()}
    first, last = 15, 14 + len(value)
    lo, hi = demand_rows
    for n, i in enumerate(sorted(value.values(), key=lambda i: -i.yearly_value_usd), first):
        put(ws, f"A{n}", i.sku_name)
        put(ws, f"B{n}", i.sku_id)
        put(ws, f"C{n}", i.unit_cost_usd, "$#,##0.00")
        put(ws, f"D{n}", f"=SUMIFS('Demand data'!$G${lo}:$G${hi},'Demand data'!$B${lo}:$B${hi},B{n})", UNITS)  # fmt: skip
        put(ws, f"E{n}", f"=C{n}*D{n}", MONEY)
        all_values = f"$E${first}:$E${last}"
        put(ws, f"F{n}", f"=SUMPRODUCT(({all_values}>E{n})*{all_values})/SUM({all_values})", PCT1)
        put(ws, f"G{n}", f'=IF(F{n}<a_share,"A",IF(F{n}<b_share,"B","C"))', bold=True)
        ws[f"G{n}"].alignment = Alignment(horizontal="center")
    name("product_sku", f"Classes!$B${first}:$B${last}")
    name("product_cost", f"Classes!$C${first}:$C${last}")
    name("product_value", f"Classes!$E${first}:$E${last}")
    name("product_class", f"Classes!$G${first}:$G${last}")
    name("service_table", "Classes!$B$6:$D$8")
    widths(ws, 34, 14, 17, 20, 16, 38, 13, 42)


def add_my_item(ws, con):
    title(ws, "My item", f"Type your own numbers over the yellow cells, then pick '{OWN}' on the "
          "Calculator tab. The example is spring roll wrappers at Birmingham.")  # fmt: skip
    put(ws, "A4", "Service level you want")
    put(ws, "C4", 0.95, PCT, color="0000FF", fill=YELLOW)
    put(ws, "D4", "from 50% up to 99.9%", color=GREY)
    level = DataValidation(type="decimal", operator="between", formula1="0.5", formula2="0.999",
                           showErrorMessage=True, error="Enter a level from 50% to 99.9%.")  # fmt: skip
    ws.add_data_validation(level)
    level.add("C4")
    put(ws, "A5", "Check your data", bold=True)
    last_week, last_order = 9 + MAX_OWN_WEEKS, 9 + MAX_WAITS
    put(ws, "C5", f'=IF(COUNT(D10:D{last_week})<13,"Needs at least 13 weeks of demand",'
        f'IF(COUNT(A10:B{last_week})<>2*COUNT(D10:D{last_week}),"Fill in shipped and shorted for every week (use 0)",'
        f'IF(COUNT(OFFSET(D10,0,0,COUNT(D10:D{last_week})))<>COUNT(D10:D{last_week}),"Do not leave empty weeks between filled ones",'
        f'IF(_xlfn.STDEV.S(D10:D{last_week})=0,"Demand is the same every week. This method needs demand that varies",'
        f'IF(COUNT(J10:J{last_order})<10,"Needs at least 10 received orders",'
        f'IF(COUNT(OFFSET(J10,0,0,COUNT(J10:J{last_order})))<>COUNT(J10:J{last_order}),"Put received orders first and open orders last",'
        f'IF(OR(COUNT(F10:F{last_order})<>COUNT(I10:I{last_order}),COUNT(G10:G{last_order})<>COUNT(I10:I{last_order}),COUNT(H10:H{last_order})<>COUNT(J10:J{last_order}),COUNT(OFFSET(I10,0,0,COUNT(I10:I{last_order})))<>COUNT(I10:I{last_order})),"Give every order an order date and a promised date, with no empty rows",'
        f'IF(MIN(J10:J{last_order})<=0,"A receipt date is on or before its order date","Ready"))))))))',
        bold=True)  # fmt: skip
    put(ws, "A7", "1. Weekly demand, oldest week first", bold=True, color=NAVY, size=12)
    put(ws, "F7", "2. Orders, received ones first, then open ones", bold=True, color=NAVY, size=12)
    header(ws, 9, ["Units shipped", "Units shorted", "", "Demand"])
    header(ws, 9, ["Order date", "Promised date", "Receipt date", "Promised wait", "Real wait"], 6)
    sku, dc = OWN_EXAMPLE
    weeks = con.execute(
        """SELECT units_shipped, units_shorted FROM outbound_issues
           WHERE sku_id = ? AND location_id = ? ORDER BY week_start DESC LIMIT ?""",
        [sku, dc, MAX_OWN_WEEKS],
    ).fetchall()[::-1]
    orders = con.execute(
        """SELECT order_date, promised_date, receipt_date FROM orders_receipts
           WHERE sku_id = ? AND dest = ? ORDER BY receipt_date IS NULL, po_id""",
        [sku, dc],
    ).fetchall()
    for n in range(10, last_week + 1):
        for col, value in zip("AB", weeks[n - 10]):
            put(ws, f"{col}{n}", value, UNITS, color="0000FF", fill=YELLOW)
        put(ws, f"D{n}", f'=IF(COUNT(A{n}:B{n})=0,"",A{n}+B{n})', UNITS)
    for n in range(10, last_order + 1):
        values = orders[n - 10] if n - 10 < len(orders) else (None, None, None)
        for col, value in zip("FGH", values):
            put(ws, f"{col}{n}", value, DATE, color="0000FF", fill=YELLOW)
        put(ws, f"I{n}", f'=IF(COUNT(F{n}:G{n})<2,"",G{n}-F{n})', "0")
        put(ws, f"J{n}", f'=IF(OR(F{n}="",H{n}=""),"",H{n}-F{n})', "0")
    widths(ws, 14, 14, 12, 12, 4, 14, 14, 14, 12, 12)
    ws.freeze_panes = "A10"


# --- The calculation ------------------------------------------------------------------------

TODAY = "=_xlfn.NORM.S.INV(todays_level)*daily_sd*SQRT(promised_wait)"
AVERAGE_ONLY = "=z_score*daily_sd*SQRT(average_wait)"
TEXTBOOK = "=z_score*SQRT(average_wait*daily_sd^2+daily_demand^2*wait_sd^2)"


def service(reorder, d="daily_demand", sd="daily_sd", waits="real_waits"):
    """Average, over every real delivery, of the chance that the stock lasts."""
    return (
        f"SUMPRODUCT(_xlfn.NORM.DIST({reorder},{d}*{waits},{sd}*SQRT({waits}),TRUE))/COUNT({waits})"
    )


def add_calculator(ws, item_count, demand_rows, order_rows, name):
    title(ws, "Safety stock calculator", "Pick an item in the yellow cell. Read down the page.")
    put(ws, "A4", "Item", bold=True, size=12)
    put(ws, "B4", START_ITEM, bold=True, size=12, color="0000FF", fill=YELLOW)
    ws.merge_cells("B4:C4")
    pick = DataValidation(type="list", formula1=f"'Item list'!$A$4:$A${4 + item_count}",
                          showErrorMessage=True, error="Pick an item from the list.")  # fmt: skip
    ws.add_data_validation(pick)
    pick.add("B4")
    put(ws, "D4", '=IF(own_item,"My item tab: "&\'My item\'!C5,"")', color="C00000", bold=True)

    put(ws, "A3", '=IF(AND(own_item,\'My item\'!C5<>"Ready"),"Fix the My item tab first.","Order more when stock falls to "&TEXT(ROUNDUP(reorder_search,0),"#,##0")&" units. "'
        '&"Today\'s setting is "&TEXT(ROUNDUP(reorder_today,0),"#,##0")&", which gives "'
        '&TEXT(service_today,"0%")&" service against a target of "&TEXT(target,"0%")&".")',
        bold=True, color=NAVY)  # fmt: skip

    a1, a2 = 13, 12 + item_count  # rows of the All items table
    row_of = f"MATCH(Calculator!$B$4,'All items'!$A${a1}:$A${a2},0)"
    dlo, dhi = demand_rows
    olo, ohi = order_rows
    own_weeks = f"COUNT('My item'!$D$10:$D${9 + MAX_OWN_WEEKS})"
    own_placed = f"COUNT('My item'!$I$10:$I${9 + MAX_WAITS})"
    own_orders = f"COUNT('My item'!$J$10:$J${9 + MAX_WAITS})"

    rows = {}
    r = 6

    def section(text):
        nonlocal r
        put(ws, f"A{r}", text, bold=True, size=12, color=NAVY)
        for col in "ABCD":
            ws[f"{col}{r}"].fill = PatternFill("solid", fgColor=PALE)
        r += 1

    def line(key, text, formula, fmt, meaning, *, is_input=False, show=True):
        nonlocal r
        put(ws, f"A{r}", text)
        put(ws, f"B{r}", formula, fmt, bold=not is_input, color="0000FF" if is_input else "000000",
            fill=YELLOW if is_input else None).alignment = Alignment(horizontal="right", vertical="center")  # fmt: skip
        shown = as_text(formula) if show and isinstance(formula, str) else ""
        put(ws, f"C{r}", shown, color=GREY, size=9, wrap=True)
        put(ws, f"D{r}", meaning, wrap=True)
        for col in "ABCD":
            ws[f"{col}{r}"].border = LINE
        ws.row_dimensions[r].height = 30
        name(key, f"Calculator!$B${r}")
        rows[key] = r
        r += 1

    for tall in (3, 4):
        ws.row_dimensions[tall].height = 24
    header(ws, 5, ["", "Answer", "Formula", "What it means"])
    ws.row_dimensions[5].height = 20

    section("Step 1. Classify the item")
    line("item_value", "Yearly value, all DCs",
         f"=IF(own_item,\"n/a\",INDEX(product_value,MATCH(INDEX('All items'!$R${a1}:$R${a2},{row_of}),product_sku,0)))",
         MONEY, "A year of demand times unit cost. Taken from the Classes tab.", show=False)  # fmt: skip
    line("variation", "Variation", "=_xlfn.STDEV.S(weekly_demand)/AVERAGE(weekly_demand)", "0.00",
         "How uneven weekly demand is. Up to 0.25 is steady.")  # fmt: skip
    line("item_class", "Class",
         f"=IF(own_item,\"\",INDEX(product_class,MATCH(INDEX('All items'!$R${a1}:$R${a2},{row_of}),product_sku,0)))"
         "&IF(variation<=x_max,\"X\",IF(variation<=y_max,\"Y\",\"Z\"))",
         None, "A, B or C for value. X, Y or Z for steadiness.", show=False)  # fmt: skip

    section("Step 2. Choose the service level")
    line("class_level", "Service level for this class",
         "=IF(own_item,'My item'!$C$4,INDEX(service_table,MATCH(LEFT(item_class),{\"A\",\"B\",\"C\"},0),"
         "MATCH(RIGHT(item_class),{\"X\",\"Y\",\"Z\"},0)))", PCT1,
         "How often a delivery should arrive before you run out. Set on the Classes tab.", show=False)  # fmt: skip
    line("your_level", "Your own level (optional)", None, PCT1,
         "Leave empty to use the class level. Type 98% to see what 98% costs.", is_input=True)  # fmt: skip
    level = DataValidation(type="decimal", operator="between", formula1="0.5", formula2="0.999",
                           showErrorMessage=True, error="Enter a level from 50% to 99.9%.")  # fmt: skip
    ws.add_data_validation(level)
    level.add(f"B{rows['your_level']}")
    line("target", "Service level used below", '=IF(your_level="",class_level,your_level)', PCT1,
         "The target that every new method below aims for.")  # fmt: skip
    line("z_score", "z", "=_xlfn.NORM.S.INV(target)", "0.000",
         "How cautious to be. A higher service level needs a higher z.")  # fmt: skip

    section("Step 3. Measure demand")
    for key, months, weeks in (("demand_3m", 3, 13), ("demand_6m", 6, 26)):
        line(key, f"Units a day, last {months} months",
             f"=AVERAGE(INDEX(weekly_demand,MAX(1,ROWS(weekly_demand)-{weeks - 1})):"
             "INDEX(weekly_demand,ROWS(weekly_demand)))/7", UNITS1,
             f"The latest {weeks} weeks, divided by 7 days.")  # fmt: skip
        ws.row_dimensions[r - 1].height = 40
    line("daily_demand", "Units a day, last 12 months", "=AVERAGE(weekly_demand)/7", UNITS1,
         "The number we use. A full year, including orders you could not fill.")  # fmt: skip
    line("demand_change", "3 months against 12", "=demand_3m/daily_demand-1", "+0%;-0%;0%",
         "If this is above 20% or below -20%, find out why before you trust either number.")  # fmt: skip
    line("daily_sd", "Std dev of daily demand", "=_xlfn.STDEV.S(weekly_demand)/SQRT(7)", UNITS1,
         "How much a day's sales jump around. Divide by the square root of 7, not by 7.")  # fmt: skip

    section("Step 4. Measure the wait for a delivery")
    line("promised_wait", "Promised wait, days", "=MEDIAN(promised_waits)", DAYS,
         "What the supplier says.")  # fmt: skip
    line("average_wait", "Real average wait, days", "=AVERAGE(real_waits)", DAYS,
         "What the receipts say.")  # fmt: skip
    line("wait_sd", "Std dev of the wait, days", "=_xlfn.STDEV.S(real_waits)", DAYS,
         "How much the wait changes from order to order.")  # fmt: skip
    line("worst_wait", "Worst wait, days", "=MAX(real_waits)", DAYS, "The slowest delivery so far.")
    line("receipts", "Deliveries measured", "=COUNT(real_waits)", "0",
         "Below about 10, do not trust the result.")  # fmt: skip
    line("overdue", "Orders open and overdue",
         f"=IF(own_item,COUNTIFS('My item'!$F$10:$F${9 + MAX_WAITS},\">0\",'My item'!$H$10:$H${9 + MAX_WAITS},\"\","
         f"'My item'!$G$10:$G${9 + MAX_WAITS},\"<\"&data_date),"
         f"COUNTIFS('Order data'!$A${olo}:$A${ohi},Calculator!$B$4,'Order data'!$E${olo}:$E${ohi},\"\","
         f"'Order data'!$D${olo}:$D${ohi},\"<\"&data_date))",
         "0", "Late already, and not in the numbers above. Many of these means the real wait is worse.",
         show=False)  # fmt: skip
    line("need_promised", "Demand during the promised wait", "=daily_demand*promised_wait", UNITS,
         "Units you sell if the supplier keeps the promise.")  # fmt: skip
    line("need_average", "Demand during the average wait", "=daily_demand*average_wait", UNITS,
         "Units you sell in a real average wait.")  # fmt: skip
    line("need_worst", "Demand during the worst wait", "=daily_demand*worst_wait", UNITS,
         "Units you sell in the worst wait so far.")  # fmt: skip

    section("Step 5. Compare four ways to size the buffer")
    ws.row_dimensions[r].height = 45
    header(ws, r, ["Method", "Safety stock", "Formula for safety stock", "What it assumes",
                   "Reorder point", "Order when stock falls to", "Real service", "Against target"])  # fmt: skip
    r += 1
    methods = [
        ("today", "1. Today: promised wait", TODAY, "=need_promised+B{r}",
         "Every delivery takes exactly as long as promised, and every item needs the same service."),
        ("average_only", "2. Real average wait only", AVERAGE_ONLY, "=need_average+B{r}",
         "Every delivery takes exactly the real average. A common half-fix."),
        ("textbook", "3. Textbook formula", TEXTBOOK, "=need_average+B{r}",
         "Waits change, and they spread evenly around the average in a bell curve."),
        ("search", "4. Every real delivery", "=search_answer-need_average", "=need_average+B{r}",
         "The next deliveries look like the past ones. No curve is assumed. See the Search tab."),
    ]  # fmt: skip
    for key, text, stock, reorder, meaning in methods:
        put(ws, f"A{r}", text, bold=True)
        put(ws, f"B{r}", stock, UNITS1, bold=True)
        put(ws, f"C{r}", as_text(stock), color=GREY, size=9, wrap=True)
        put(ws, f"D{r}", meaning, wrap=True)
        put(ws, f"E{r}", reorder.format(r=r), UNITS1)
        put(ws, f"F{r}", f"=ROUNDUP(E{r},0)", UNITS, bold=True)
        put(ws, f"G{r}", "=" + service(f"E{r}"), PCT1, bold=True)
        put(ws, f"H{r}", f'=IF(ROUND(target-G{r},3)<=0,"Meets it",'
            f'TEXT((target-G{r})*100,"0.0")&" points short")')  # fmt: skip
        ws[f"H{r}"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        for col in "ABCDEFGH":
            ws[f"{col}{r}"].border = LINE
        ws.row_dimensions[r].height = 45
        name(f"stock_{key}", f"Calculator!$B${r}")
        name(f"reorder_{key}", f"Calculator!$E${r}")
        name(f"service_{key}", f"Calculator!$G${r}")
        r += 1
    good = FormulaRule(
        formula=[f'H{r - 4}="Meets it"'], fill=PatternFill("solid", bgColor="D5EDDB")
    )
    bad = FormulaRule(formula=[f"ROUND(target-G{r - 4},3)>0"], fill=PatternFill("solid", bgColor="F9D9D5"))  # fmt: skip
    for rule in (good, bad):
        ws.conditional_formatting.add(f"G{r - 4}:H{r - 1}", rule)

    section("Step 6. Try your own reorder point")
    line("trial_reorder", "Reorder point to test", 1500, UNITS,
         "Type any number and watch the service level below.", is_input=True)  # fmt: skip
    line("trial_service", "Real service it gives", "=" + service("trial_reorder"), PCT1,
         "To get Excel to find the number: Data, What-If Analysis, Goal Seek. Set this cell to your "
         "target, by changing the cell above.")  # fmt: skip
    ws.row_dimensions[r - 1].height = 45

    name("own_item", f'Calculator!$B$4="{OWN}"')
    first_demand = f"INDEX('All items'!$T${a1}:$T${a2},{row_of})"
    first_order = f"INDEX('All items'!$U${a1}:$U${a2},{row_of})"
    n_orders = f"INDEX('All items'!$V${a1}:$V${a2},{row_of})"
    n_placed = f"INDEX('All items'!$W${a1}:$W${a2},{row_of})"

    def pick_range(own_sheet_col, own_count, sheet, col, lo, hi, start, count):
        return (
            f"IF(Calculator!$B$4=\"{OWN}\",'My item'!${own_sheet_col}$10:INDEX('My item'!${own_sheet_col}$10:${own_sheet_col}$69,{own_count}),"
            f"INDEX('{sheet}'!${col}${lo}:${col}${hi},{start}):INDEX('{sheet}'!${col}${lo}:${col}${hi},{start}+{count}-1))"
        )

    name(
        "weekly_demand", pick_range("D", own_weeks, "Demand data", "G", dlo, dhi, first_demand, 52)
    )
    name(
        "weekly_shipped", pick_range("A", own_weeks, "Demand data", "E", dlo, dhi, first_demand, 52)
    )
    name(
        "real_waits",
        pick_range("J", own_orders, "Order data", "G", olo, ohi, first_order, n_orders),
    )
    name("promised_waits", pick_range("I", own_placed, "Order data", "F", olo, ohi, first_order, n_placed))  # fmt: skip
    widths(ws, 33, 16, 44, 56, 14, 14, 12, 20)
    ws.freeze_panes = "A6"


def add_deliveries(ws):
    title(ws, "Deliveries", "Each row is one real delivery of the item on the Calculator tab, "
          "quickest first. How likely is the stock to last until it arrives?")  # fmt: skip
    header(ws, 4, ["Delivery", "Real wait (days)", "Days late", "1. Today", "2. Average wait only",
                   "3. Textbook formula", "4. Every real delivery", "Your own reorder point"])  # fmt: skip
    points = ["reorder_today", "reorder_average_only", "reorder_textbook", "reorder_search",
              "trial_reorder"]  # fmt: skip
    put(ws, "A5", "Reorder point")
    put(ws, "A6", "Real service", bold=True)
    first, last = 7, 6 + MAX_WAITS
    for col, point in zip("DEFGH", points):
        put(ws, f"{col}5", f"={point}", UNITS)
        put(ws, f"{col}6", f"=AVERAGE({col}{first}:{col}{last})", PCT1, bold=True, fill=PALE)
        for n in range(first, last + 1):
            chance = f"_xlfn.NORM.DIST({point},daily_demand*$B{n},daily_sd*SQRT($B{n}),TRUE)"
            put(ws, f"{col}{n}", f'=IF($B{n}="","",{chance})', PCT)
    for n in range(first, last + 1):
        put(ws, f"A{n}", f'=IF(ROW()-{first - 1}<=receipts,ROW()-{first - 1},"")', "0")
        put(ws, f"B{n}", f'=IF(A{n}="","",SMALL(real_waits,A{n}))', "0")
        put(ws, f"C{n}", f'=IF(A{n}="","",B{n}-promised_wait)', "0")
    weak = FormulaRule(formula=[f'AND(D{first}<>"",D{first}<0.5)'], fill=PatternFill("solid", bgColor="F9D9D5"))  # fmt: skip
    ws.conditional_formatting.add(f"D{first}:H{last}", weak)

    put(ws, "J4", "Days late", bold=True, color="FFFFFF", fill=NAVY)
    put(ws, "K4", "Deliveries", bold=True, color="FFFFFF", fill=NAVY)
    late = f"$C${first}:$C${last}"
    bins = [("On time", None, 0), ("1 to 3", 0, 3), ("4 to 7", 3, 7), ("8 to 14", 7, 14),
            ("15 to 21", 14, 21), ("22 to 28", 21, 28), ("29 or more", 28, None)]  # fmt: skip
    for n, (text, above, upto) in enumerate(bins, 5):
        tests = [f'{late},">{above}"'] * (above is not None) + [f'{late},"<={upto}"'] * (upto is not None)  # fmt: skip
        put(ws, f"J{n}", text)
        put(ws, f"K{n}", f"=COUNTIFS({','.join(tests)})", "0")
    chart = BarChart()
    chart.title = "How late do deliveries arrive?"
    chart.add_data(Reference(ws, min_col=11, min_row=4, max_row=11), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=10, min_row=5, max_row=11))
    chart.legend = None
    chart.x_axis.title, chart.y_axis.title = "Days after the promised date", "Deliveries"
    for part in (chart.title, chart.x_axis.title, chart.y_axis.title):
        part.overlay = False
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.majorGridlines = None
    chart.y_axis.number_format = "0"
    chart.roundedCorners = False
    chart.gapWidth = 40
    chart.series[0].graphicalProperties.solidFill = NAVY
    chart.width, chart.height = 17, 9
    ws.add_chart(chart, "J14")
    widths(ws, 14, 12, 10, 12, 14, 14, 14, 14, 3, 14, 12)
    ws.freeze_panes = "A7"


def add_search(ws):
    title(ws, "Search", "No formula gives this reorder point directly, so we find it by halving. "
          "Guess the middle, check the service level, keep the half that holds the answer.")  # fmt: skip
    header(ws, 4, ["Guess", "Lowest it can be", "Highest it can be", "Try the middle",
                   "Real service", "Next move"])  # fmt: skip
    for i in range(HALVINGS):
        n = 5 + i
        if i == 0:
            low, high = 0, "=daily_demand*worst_wait+6*daily_sd*SQRT(worst_wait)"
        else:
            low = f"=IF(E{n - 1}<target,D{n - 1},B{n - 1})"
            high = f"=IF(E{n - 1}<target,C{n - 1},D{n - 1})"
        put(ws, f"A{n}", i + 1, "0")
        put(ws, f"B{n}", low, "#,##0.00")
        put(ws, f"C{n}", high, "#,##0.00")
        put(ws, f"D{n}", f"=(B{n}+C{n})/2", "#,##0.00")
        put(ws, f"E{n}", "=" + service(f"D{n}"), "0.00%")
        put(ws, f"F{n}", f'=IF(E{n}<target,"Too low, go up","High enough, go down")', color=GREY)
    end = 5 + HALVINGS
    put(ws, f"A{end}", "Answer", bold=True, fill=PALE)
    put(ws, f"D{end}", f"=D{end - 1}", "#,##0.00", bold=True, fill=PALE)
    put(ws, f"E{end}", f"=E{end - 1}", "0.00%", bold=True, fill=PALE)
    ws.parent.defined_names["search_answer"] = DefinedName(
        "search_answer", attr_text=f"Search!$D${end}"
    )
    widths(ws, 10, 18, 18, 18, 14, 26)
    ws.freeze_panes = "A5"


def add_mistakes(ws):
    title(ws, "Mistakes", "What five common spreadsheet slips do to the item on the Calculator tab. "
          "Each one uses the textbook formula with one thing wrong.")  # fmt: skip
    header(ws, 4, ["Slip", "What goes wrong", "Units a day", "Std dev a day", "Average wait",
                   "Std dev of wait", "Reorder point", "Real service", "Units against row 1"])  # fmt: skip
    trimmed = "Deliveries!$B$7:INDEX(Deliveries!$B$7:$B$66,receipts-3)"
    cases = [
        ("None: the textbook formula", "Nothing. Compare the rows below with this one.",
         "=daily_demand", "=daily_sd", "=average_wait", "=wait_sd"),
        ("Average wait only", "The formula has no term for late deliveries, so it treats the wait as fixed.",
         "=daily_demand", "=daily_sd", "=average_wait", 0),
        ("Promised wait only", "The supplier's promise replaces the real wait.",
         "=daily_demand", "=daily_sd", "=promised_wait", 0),
        ("Deleting the 3 slowest deliveries", "They look like outliers. They are the reason you need a buffer.",
         "=daily_demand", "=daily_sd", f"=AVERAGE({trimmed})", f"=_xlfn.STDEV.S({trimmed})"),
        ("Shipments instead of demand", "Weeks with empty shelves look like weeks with no customers.",
         "=AVERAGE(weekly_shipped)/7", "=_xlfn.STDEV.S(weekly_shipped)/SQRT(7)", "=average_wait", "=wait_sd"),
        ("Dividing the weekly std dev by 7", "Good and bad days partly cancel out, so divide by the square root of 7.",
         "=daily_demand", "=_xlfn.STDEV.S(weekly_demand)/7", "=average_wait", "=wait_sd"),
    ]  # fmt: skip
    for n, (slip, why, d, sd, wait, wait_sd) in enumerate(cases, 5):
        put(ws, f"A{n}", slip, bold=True, wrap=True)
        put(ws, f"B{n}", why, wrap=True)
        for col, value in zip("CDEF", (d, sd, wait, wait_sd)):
            put(ws, f"{col}{n}", value, UNITS1)
        put(ws, f"G{n}", f"=C{n}*E{n}+z_score*SQRT(E{n}*D{n}^2+C{n}^2*F{n}^2)", UNITS, bold=True)
        put(ws, f"H{n}", "=" + service(f"G{n}"), PCT1, bold=True)
        put(ws, f"I{n}", f"=G{n}-$G$5", "+#,##0;-#,##0;0")
        ws.row_dimensions[n].height = 34
    put(ws, "A12", "Real service always uses the true demand and every real delivery.", color=GREY)
    put(ws, "A14", "One more slip to watch for", bold=True, color=NAVY, size=12)
    put(ws, "A15", "An order that has not arrived has an empty receipt date. Excel reads empty as 0, so "
        "receipt date minus order date gives:")  # fmt: skip
    put(ws, "A16", "=0-DATE(2026,12,1)", UNITS, bold=True, color="C00000").alignment = Alignment(horizontal="left")  # fmt: skip
    put(ws, "B16", "days. One such row wrecks the average. The Order data tab leaves the wait "
        "empty instead.")  # fmt: skip
    widths(ws, 34, 58, 12, 12, 12, 12, 13, 12, 14)


def add_all_items(ws, con, items, label, sized, demand_rows, order_rows):
    title(ws, "All items", "All 96 non-seasonal items at once. This shows where the formulas work "
          "and where they break.")  # fmt: skip
    first, last = 13, 12 + len(sized)
    header(ws, 4, ["Method", "Items below target", "Out of", "Share that miss"])
    for n, (text, col) in enumerate(
        [("1. Today: promised wait", "J"), ("2. Real average wait only", "L"),
         ("3. Textbook formula", "N")], 5):  # fmt: skip
        put(ws, f"A{n}", text)
        gap = f"$C${first}:$C${last}-${col}${first}:${col}${last}"
        put(ws, f"B{n}", f"=SUMPRODUCT(--({gap}>miss_margin))", "0", bold=True)
        put(ws, f"C{n}", f"=ROWS($A${first}:$A${last})", "0")
        put(ws, f"D{n}", f"=B{n}/C{n}", PCT)
    put(ws, "A8", "An item counts as below target when it misses by more than one percentage point. "
        "Change that margin on the Classes tab.", color=GREY)  # fmt: skip
    put(
        ws,
        "A9",
        "The 'Python' column holds plain numbers from the Week 1 solver. Excel would need one search per "
        "item to match them. They do not change when you edit a yellow cell.",
        color=GREY,
    )
    put(ws, "A10", "Look at 'Std dev of wait'. In this data the textbook formula is fine below 3 days, and nearly always "
        "breaks above 4.", color=GREY)  # fmt: skip
    header(ws, 12, [
        "Item", "Class", "Target", "Units a day", "Std dev a day", "Promised wait", "Average wait",
        "Std dev of wait", "Today: reorder point", "Today: real service",
        "Average wait only: reorder point", "Average wait only: real service",
        "Textbook: reorder point", "Textbook: real service", "Python: reorder point",
        "Textbook is short by (units)", "Verdict on the textbook formula", "SKU", "DC",
        "First demand row", "First order row", "Deliveries",
        "Orders placed",
    ])  # fmt: skip
    ws.row_dimensions[12].height = 58
    dlo, dhi = demand_rows
    olo, ohi = order_rows
    dcol = f"'Demand data'!$G${dlo}:$G${dhi}"
    pcol, wcol = (f"'Order data'!${c}${olo}:${c}${ohi}" for c in "FG")
    for n, key in enumerate(sized, first):
        item = items[key]
        history = demand(con, *key), lead_times(con, *key, AS_OF).observed_days
        python = buffer_from_distribution(*history[0], history[1], item.service_target)
        weekly = f"INDEX({dcol},T{n}):INDEX({dcol},T{n}+51)"
        waits = f"INDEX({wcol},U{n}):INDEX({wcol},U{n}+V{n}-1)"
        promises = f"INDEX({pcol},U{n}):INDEX({pcol},U{n}+W{n}-1)"
        real_from = {col: "=" + service(f"{col}{n}", f"D{n}", f"E{n}", waits) for col in "IKM"}
        variation = f"_xlfn.STDEV.S({weekly})/AVERAGE({weekly})"
        xyz = f'IF({variation}<=x_max,"X",IF({variation}<=y_max,"Y","Z"))'
        values = {
            "A": (label[key], None),
            "B": (f'=INDEX(product_class,MATCH(R{n},product_sku,0))&{xyz}', None),
            "C": (f'=INDEX(service_table,MATCH(LEFT(B{n}),{{"A","B","C"}},0),MATCH(RIGHT(B{n}),{{"X","Y","Z"}},0))', PCT),
            "D": (f"=AVERAGE({weekly})/7", UNITS1),
            "E": (f"=_xlfn.STDEV.S({weekly})/SQRT(7)", UNITS1),
            "F": (f"=MEDIAN({promises})", "0"),
            "G": (f"=AVERAGE({waits})", DAYS),
            "H": (f"=_xlfn.STDEV.S({waits})", DAYS),
            "I": (f"=D{n}*F{n}+_xlfn.NORM.S.INV(todays_level)*E{n}*SQRT(F{n})", UNITS),
            "J": (real_from["I"], PCT1),
            "K": (f"=D{n}*G{n}+_xlfn.NORM.S.INV(C{n})*E{n}*SQRT(G{n})", UNITS),
            "L": (real_from["K"], PCT1),
            "M": (f"=D{n}*G{n}+_xlfn.NORM.S.INV(C{n})*SQRT(G{n}*E{n}^2+D{n}^2*H{n}^2)", UNITS),
            "N": (real_from["M"], PCT1),
            "O": (round(python.reorder_point, 2), UNITS),
            "P": (f"=O{n}-M{n}", "#,##0;-#,##0;0"),
            "Q": (f'=IF(C{n}-N{n}>miss_margin,"Breaks: use every delivery","Close enough")', None),
            "R": (key[0], None),
            "S": (key[1], None),
            "T": (f"=MATCH(A{n},'Demand data'!$A${dlo}:$A${dhi},0)", "0"),
            "U": (f"=MATCH(A{n},'Order data'!$A${olo}:$A${ohi},0)", "0"),
            "V": (f"=COUNTIFS('Order data'!$A${olo}:$A${ohi},A{n},{wcol},\">0\")", "0"),
            "W": (f"=COUNTIF('Order data'!$A${olo}:$A${ohi},A{n})", "0"),
        }  # fmt: skip
        for col, (value, fmt) in values.items():
            put(ws, f"{col}{n}", value, fmt, color="0000FF" if col == "O" else "000000")
        ws[f"B{n}"].alignment = Alignment(horizontal="center")
        ws[f"Q{n}"].alignment = Alignment(horizontal="left", indent=1)
    for col in "JLN":
        miss = FormulaRule(formula=[f"$C{first}-{col}{first}>miss_margin"], fill=PatternFill("solid", bgColor="F9D9D5"))  # fmt: skip
        ws.conditional_formatting.add(f"{col}{first}:{col}{last}", miss)
    ws.auto_filter.ref = f"A12:W{last}"
    widths(
        ws, 36, 11, 9, 11, 11, 11, 11, 11, 12, 12, 14, 14, 12, 12, 12, 13, 27, 12, 8, 10, 10, 11, 11
    )
    ws.freeze_panes = "B13"


def add_start(ws):
    title(ws, "Safety stock in Excel", "Month 1, Week 1 add-on. Northfield Pantry is a fictional "
          "grocery company, and all the data is invented.")  # fmt: skip
    r = 4

    def heading(text):
        nonlocal r
        put(ws, f"A{r}", text, bold=True, size=12, color=NAVY)
        r += 1

    def row(left, right, link=None, fill=None):
        nonlocal r
        cell = put(ws, f"A{r}", left, bold=True, fill=fill)
        if link:
            cell.hyperlink = f"#'{link}'!A1"
            cell.font = Font(name="Arial", size=10, bold=True, color="0563C1", underline="single")
        put(ws, f"B{r}", right, wrap=True)
        ws.row_dimensions[r].height = 30
        r += 1

    heading("What to do")
    row(
        "1",
        "Open the Calculator tab. It starts on spring roll wrappers at Rotterdam. Read steps 1 to 5.",
    )
    row("2", "Pick another item in the yellow cell. Everything recalculates.")
    row("3", "Look at All items to see which items the textbook formula gets wrong.")
    row("4", f"Type your own numbers into My item, then pick '{OWN}' on the Calculator tab.")
    r += 1
    heading("Cell colours")
    row("Yellow", "You can change these.", fill=YELLOW)
    row("White", "Formulas and data. Leave these alone.")
    r += 1
    heading("Tabs")
    for tab, text in [
        ("Calculator", "One item, step by step, with the four methods side by side."),
        ("Deliveries", "Every real delivery of that item, and the chance the stock lasts until it arrives."),
        ("Search", "How to find a reorder point that no formula gives you directly."),
        ("Mistakes", "Five common spreadsheet slips and what each one does to the answer."),
        ("All items", "All 96 non-seasonal items, with the ones where the formula breaks marked."),
        ("Classes", "How items get their class, and the service level for each class."),
        ("My item", "Space for your own demand and orders."),
        ("Demand data", "52 weeks of demand, one row per item and week."),
        ("Order data", "Two years of orders, one row per order."),
    ]:  # fmt: skip
        row(tab, text, link=tab)
    r += 1
    heading("Words you need")
    for word, text in [
        ("Item", "One product at one warehouse (DC, distribution centre)."),
        ("Wait, or lead time", "Days from placing an order to receiving it."),
        ("Safety stock", "Extra stock in case demand is higher or the delivery is later than normal."),
        ("Reorder point", "The stock level at which you place the next order. Demand during the wait, plus safety stock."),
        ("Service level", "The chance that a delivery arrives before you run out."),
        ("Real service", "The service level a reorder point would give, averaged over every delivery the supplier has made."),
        ("Standard deviation (std dev)", "How far numbers usually sit from their average. Zero means they never change."),
    ]:  # fmt: skip
        row(word, text)
    widths(ws, 32, 100)


if __name__ == "__main__":
    main()
