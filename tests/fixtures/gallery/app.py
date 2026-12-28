from kit import *
import json
app = App("World gallery", "Walk through art from any country")
seen = app.table("seen", [("title", "text", "Title"), ("country", "text", "Country")])


@app.action("art")
def art(data):
    place = str(data.get("place", ""))[:60].replace(" ", "%20")
    found = web_json(f"https://openaccess-api.clevelandart.org/api/artworks/?q={place}&has_image=1&limit=12")["data"]
    return [{"title": a["title"], "date": a.get("creation_date") or "", "by": ", ".join(a.get("culture") or []), "text": a.get("description") or a.get("tombstone") or "", "image": a["images"]["web"]["url"]} for a in found if (a.get("images") or {}).get("web")]


@app.summary
def summary():
    return {"Works seen": seen.count()}
