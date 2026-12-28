# Elvin app kit, for the builder

An app is one file, app.py. It must end by defining a module-level variable `app` (an App). Do not call app.run().

```python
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
```

Rules:
- Field types: text, number, money, date (YYYY-MM-DD), bool, choice (needs a list of choices), note (long text).
- Table methods: all(order=, desc=, where=, args=), get(id), add(**values), update(id, **values), delete(id), sum(field, where=, args=), count(where=, args=). Rows are dicts with "id" and "created". money and number come back as floats, bool as True/False.
- App(title, description, icon=, look=). icon and look are in the app spec. The kit draws the header from them, so never repeat the title with a heading.
- Every ctx helper returns an HTML string. Use them in this order, and leave out what the app does not need:
  - hero(label, value, sub=None, part=None, whole=None): the one figure the member came for. part and whole add a progress bar. Show it only when there are rows.
  - list(rows, title, table=, sub=, amount=, due=, done=, empty=, empty_sub=): the main view. Each row opens an edit page by itself. The arguments are field names, sub can be a list. due shows "Tomorrow" or "3 days late". done is a bool field (stays ticked) or a date field (ticked for today only, right for daily medicines and habits). Always write a friendly empty and empty_sub.
  - stats([(label, value), ...]): two to four smaller figures.
  - bars(title, pairs, as_money=False): totals by category or by person. progress(label, part, whole, sub=None): a goal.
  - table(rows, columns, table=): only when several numbers per row must be compared.
  - form(table, fields=None, submit="Add a bill"): becomes one button that opens a panel with voice entry. Leave out fields the member fills in later, such as paid.
  - heading(text, sub), text(s), notice(s, kind="info|ok|warn|err"), link(text, href), button(text, "/path", id=1) which posts to your own POST page, section(*parts), page(*parts).
- A page handler takes ctx and returns ctx.page(...) or ctx.redirect("/", msg="Saved").
- ctx.form(table) posts to the kit, which saves the row and redirects back to "/" with a message. You never write the save code. The address is /t/<table name>/add, so a check that adds a row is {"method": "POST", "path": "/t/bills/add", "data": {"name": "Water"}, "expect_text": "Water"}.
- POST handlers for custom actions: @app.page("/pay", methods=("POST",)) then read ctx.posted["id"] (the submitted values).
- Helpers: money(v), today(), parse_date(s), days_until(s), nice_date(s), due_words(s), esc(s). ctx.currency is the currency symbol. ctx.today is today's date string.
- ctx.docs.list() returns the member's documents [{"id","name","size"}], ctx.docs.text(id) returns the text of one. Both are empty when the app has no document access. Do not parse documents with regexes beyond simple amount and date searches.
- app.summary registers a function returning a small dict of totals for the family board. Always define one.
- Never import urllib, socket, subprocess, os.system, or anything that reaches the network or the shell.
- One hero, one list and one form is a complete app. Add stats or bars only when they answer a real question. Labels are short and in sentence case. No decorative text, no emoji, no HTML of your own.
