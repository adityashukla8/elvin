from kit import *
app = App("Bills due", "Which bills and premiums are due this month")
bills = app.table("bills", [("name", "text", "What"), ("amount", "money", "Amount"), ("due", "date", "Due on"), ("paid", "bool", "Paid"), ("kind", "choice", "Kind", ["Electricity", "Insurance", "Phone", "Other"])])
@app.page("/")
def home(ctx):
    rows = bills.all(order="due")
    soon = [r for r in rows if not r["paid"] and days_until(r["due"]) is not None and days_until(r["due"]) <= 31]
    return ctx.page(ctx.heading("Bills due", "Everything due in the next month"),
        ctx.stats([("Due this month", money(sum(r["amount"] for r in soon))), ("Items", len(soon))]),
        ctx.table(rows, [("name", "What"), ("amount", "Amount"), ("due", "Due on"), ("paid", "Paid")], table=bills),
        ctx.form(bills, submit="Add a bill"))
@app.summary
def summary():
    rows = bills.all()
    return {"Due this month": money(sum(r["amount"] for r in rows if not r["paid"])), "Unpaid items": sum(1 for r in rows if not r["paid"])}
