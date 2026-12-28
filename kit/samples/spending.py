from kit import *
app = App("House spending", "What we spent this month, and who paid", icon="home", look="pine")
sp = app.table("spends", [("what", "text", "What for"), ("amount", "money", "Amount"), ("who", "choice", "Who paid", ["Mum", "Dad", "Me"]), ("day", "date", "Day")])
@app.page("/")
def home(ctx):
    rows = [r for r in sp.all(order="day", desc=True) if r["day"][:7] == ctx.today[:7]]
    by = {}
    for r in rows:
        by[r["who"]] = by.get(r["who"], 0) + r["amount"]
    return ctx.page(
        ctx.hero("Spent this month", money(sum(r["amount"] for r in rows)), sub=f"{len(rows)} payments") if rows else "",
        ctx.bars("Who paid", by.items(), as_money=True),
        ctx.list(rows, "what", table=sp, sub=["who", "day"], amount="amount", empty="Nothing spent yet", empty_sub="Say it out loud: vegetables, 240, paid by me."),
        ctx.form(sp, submit="Add a payment"))
@app.summary
def summary():
    return {"Spent this month": money(sum(r["amount"] for r in sp.all() if r["day"][:7] == today()[:7]))}
