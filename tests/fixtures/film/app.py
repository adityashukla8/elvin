from kit import *
app = App("Explain it to me", "Turns any text into a short narrated film")
films = app.table("films", [("title", "text", "Title"), ("script", "note", "Script")])


@app.summary
def summary():
    return {"Films": films.count()}
