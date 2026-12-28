from kit import *
app = App("Game maker", "Ask for a game, play it, keep it")
games = app.table("games", [("title", "text", "Title"), ("data", "note", "Game"), ("best", "number", "Best score")])


@app.summary
def summary():
    return {"Games": games.count()}
