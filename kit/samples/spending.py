from kit import *
app = App("My spending", "What I spent this month, and on what", icon="home", look="pine")
sp = app.table("spends", [("what", "text", "What for"), ("amount", "money", "Amount"), ("kind", "choice", "Kind", ["Home", "Food", "Bills", "Learning", "Travel", "Other"]), ("day", "date", "Day")])
@app.page("/")
def home(ctx):
    rows = [r for r in sp.all(order="day", desc=True) if r["day"][:7] == ctx.today[:7]]
    by = {}
    for r in rows:
        by[r["kind"]] = by.get(r["kind"], 0) + r["amount"]
    return ctx.page(
        ctx.hero("Spent this month", money(sum(r["amount"] for r in rows)), sub=f"{len(rows)} payments") if rows else "",
        ctx.bars("Where it went", sorted(by.items(), key=lambda x: -x[1]), as_money=True),
        ctx.list(rows, "what", table=sp, sub=["kind", "day"], amount="amount", empty="Nothing spent yet", empty_sub="Say it out loud: vegetables, 240, food."),
        ctx.form(sp, submit="Add a payment"))
@app.summary
def summary():
    return {"Spent this month": money(sum(r["amount"] for r in sp.all() if r["day"][:7] == today()[:7]))}
