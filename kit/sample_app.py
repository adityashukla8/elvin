from kit import *
app = App("Bills due", "Which bills and premiums are due this month", icon="bill", look="gold")
bills = app.table("bills", [("name", "text", "What"), ("amount", "money", "Amount"), ("due", "date", "Due on"), ("paid", "bool", "Paid"), ("kind", "choice", "Kind", ["Electricity", "Insurance", "Phone", "Other"])])
@app.page("/")
def home(ctx):
    rows = bills.all(order="due")
    month = [r for r in rows if r["paid"] or (days_until(r["due"]) is not None and days_until(r["due"]) <= 31)]
    left = [r for r in month if not r["paid"]]
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + r["amount"]
    return ctx.page(
        ctx.hero("Left to pay this month", money(sum(r["amount"] for r in left)), sub=f"{len(month) - len(left)} of {len(month)} paid", part=len(month) - len(left), whole=len(month)) if rows else "",
        ctx.list(rows, "name", table=bills, sub="kind", amount="amount", due="due", done="paid", empty="No bills yet", empty_sub="Add one and Elvin will show what is due, and when."),
        ctx.bars("Where it goes", kinds.items(), as_money=True),
        ctx.form(bills, fields=["name", "amount", "due", "kind"], submit="Add a bill"))
@app.summary
def summary():
    rows = bills.all()
    return {"Left to pay": money(sum(r["amount"] for r in rows if not r["paid"])), "Unpaid bills": sum(1 for r in rows if not r["paid"])}
