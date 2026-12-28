"""Starts the app's current version. The kit and app.py live under APP_DIR."""
import importlib.util, os, sys
APP_DIR = os.environ.get("APP_DIR", "/home/sprite/app")
sys.path.insert(0, os.path.join(APP_DIR, "kit"))
cur = open(os.path.join(APP_DIR, "current")).read().strip() if os.path.exists(os.path.join(APP_DIR, "current")) else "v1"
path = os.path.join(APP_DIR, "versions", cur, "app.py")
spec = importlib.util.spec_from_file_location("app", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
page = os.path.join(APP_DIR, "versions", cur, "page.html")
if os.path.exists(page):
    mod.app.page_path = page
mod.app.run(int(os.environ.get("PORT", "8080")))
