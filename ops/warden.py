#!/usr/bin/env python3
"""Run from the owner's machine with the organization token: put a spend limit on every hm-x- Sprite that lacks one,
and delete checkers and preview forks older than a day. The hub's narrow token cannot do either."""
import os, sys, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spritesapi import Sprites
for line in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
S = Sprites(os.environ["SPRITES_TOKEN"])
limit = os.environ.get("APP_SPEND_LIMIT", "0.15")
total = 0.0
for s in S.list():
    n = s.get("name", "")
    sl = s.get("spend_limit") or {}
    total += (sl.get("current_month_spend_cents") or 0) / 100
    if n.startswith("hm-x-") and not sl.get("amount_cents"):
        S.set_spend_limit(n, limit); print("limit set", n)
    if n.startswith("hm-x-check-") or "-pv" in n:
        created = s.get("created_at") or s.get("create_time") or ""
        try:
            age = time.time() - datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
        except Exception:
            age = 0
        if age > 86400:
            S.delete(n); print("deleted stale", n)
print(f"month to date across all Sprites: ${total:.2f}")
