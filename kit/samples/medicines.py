from kit import *
app = App("Mum's medicines", "What to take today, and what is running low", icon="pill", look="rose")
meds = app.table("meds", [("name", "text", "Medicine"), ("when", "choice", "When", ["Morning", "Afternoon", "Night"]), ("taken", "date", "Taken today"), ("left", "number", "Tablets left")])
@app.page("/")
def home(ctx):
    rows = sorted(meds.all(), key=lambda r: (["Morning", "Afternoon", "Night"].index(r["when"]) if r["when"] in ("Morning", "Afternoon", "Night") else 3, r["name"]))
    done = sum(1 for r in rows if r["taken"] == ctx.today)
    low = [r["name"] for r in rows if 0 < r["left"] <= 7]
    return ctx.page(
        ctx.hero("Taken today", f"{done} of {len(rows)}", part=done, whole=len(rows)) if rows else "",
        ctx.notice("Running low: " + ", ".join(low), "warn") if low else "",
        ctx.list(rows, "name", table=meds, sub="when", done="taken", empty="No medicines yet", empty_sub="Add each one once. The ticks clear themselves every morning."),
        ctx.form(meds, fields=["name", "when", "left"], submit="Add a medicine"))
@app.summary
def summary():
    rows = meds.all()
    return {"Taken today": f"{sum(1 for r in rows if r['taken'] == today())} of {len(rows)}"}
