from kit import *
app = App("Family policies", "Every policy, its due date and who to call", icon="shield", look="sky")
pol = app.table("policies", [("name", "text", "Policy"), ("covers", "text", "Who it covers"), ("premium", "money", "Premium"), ("due", "date", "Next due"), ("agent", "text", "Who to call")])
@app.page("/")
def home(ctx):
    rows = pol.all(order="due")
    nxt = next((r for r in rows if (days_until(r["due"]) or 0) >= 0), None)
    return ctx.page(
        ctx.hero("Next premium", money(nxt["premium"]), sub=f"{nxt['name']}, {due_words(nxt['due'])[0].lower()}") if nxt else "",
        ctx.list(rows, "name", table=pol, sub=["covers", "agent"], amount="premium", due="due", empty="No policies yet", empty_sub="Add one and Elvin will keep its due date in view."),
        ctx.stats([("Policies", len(rows)), ("A year", money(sum(r["premium"] for r in rows)))]) if rows else "",
        ctx.form(pol, submit="Add a policy"))
@app.summary
def summary():
    return {"Policies": pol.count(), "Premiums a year": money(pol.sum("premium"))}
