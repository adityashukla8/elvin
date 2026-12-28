from kit import *
app = App("Touch and tell", "Press any part of a 3D model to hear about it")
models = app.table("models", [("name", "text", "Name"), ("data", "note", "Model")])


@app.summary
def summary():
    return {"Models": models.count()}
