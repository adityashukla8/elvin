# Elf app kit, for the builder

An app is one file, app.py. It must end by defining a module-level variable `app` (an App). Do not call app.run().

```python
from kit import *
import datetime

app = App("Bills due", "Which bills and premiums are due this month")

bills = app.table("bills", [
    ("name", "text", "What"),
    ("amount", "money", "Amount"),
    ("due", "date", "Due on"),
    ("paid", "bool", "Paid"),
    ("kind", "choice", "Kind", ["Electricity", "Insurance", "Phone", "Other"]),
])

@app.page("/")
def home(ctx):
    rows = bills.all(order="due")
    soon = [r for r in rows if not r["paid"] and days_until(r["due"]) is not None and days_until(r["due"]) <= 31]
    return ctx.page(
        ctx.heading("Bills due", "Everything due in the next month"),
        ctx.stats([("Due this month", money(sum(r["amount"] for r in soon))), ("Items", len(soon))]),
        ctx.table(rows, [("name", "What"), ("amount", "Amount"), ("due", "Due on"), ("paid", "Paid")], table=bills),
        ctx.form(bills, submit="Add a bill"),
    )

@app.summary
def summary():
    rows = bills.all()
    return {"Due this month": money(sum(r["amount"] for r in rows if not r["paid"])), "Unpaid items": sum(1 for r in rows if not r["paid"])}
```

Rules:
- Field types: text, number, money, date (YYYY-MM-DD), bool, choice (needs a list of choices), note (long text).
- Table methods: all(order=, desc=, where=, args=), get(id), add(**values), update(id, **values), delete(id), sum(field, where=, args=), count(where=, args=). Rows are dicts with "id" and "created". money and number come back as floats, bool as True/False.
- Ctx helpers return HTML strings: heading(text, sub), text(s), notice(s, kind="info|ok|warn|err"), stats([(label, value), ...]), table(rows, columns, table=None), form(table, fields=None, submit="Add", values=None), link(text, href), section(*parts), page(*parts).
- A page handler takes ctx and returns ctx.page(...) or ctx.redirect("/", msg="Saved").
- ctx.form(table) posts to the kit, which saves the row and redirects back to "/" with a message. You never write the save code.
- POST handlers for custom actions: @app.page("/pay", methods=("POST",)) then read ctx.posted["id"] (the submitted values).
- Helpers: money(v), today(), parse_date(s), days_until(s), esc(s). ctx.currency is the currency symbol. ctx.today is today's date string.
- ctx.docs.list() returns the member's documents [{"id","name","size"}], ctx.docs.text(id) returns the text of one. Both are empty when the app has no document access. Do not parse documents with regexes beyond simple amount and date searches.
- app.summary registers a function returning a small dict of totals for the family board. Always define one.
- Never import urllib, socket, subprocess, os.system, or anything that reaches the network or the shell.
- Keep the page short and plain. One heading, totals, the table, then the form at the bottom. No decorative text.
