from kit import *
app = App("Through time", "An illustrated timeline of anything")
lines = app.table("timelines", [("title", "text", "Title"), ("data", "note", "Events")])


@app.summary
def summary():
    return {"Timelines": lines.count()}
