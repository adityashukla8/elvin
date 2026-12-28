"""Small client for the Fly.io Sprites 2 HTTP API. Standard library only.

Used by the ops scripts and by the hub. Every call needs SPRITES_TOKEN in the
environment, or a token passed in. Streaming operations (create, fork, exec,
checkpoint, restore) return the parsed NDJSON events.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.sprites.dev/v1"
VERSION = "2026-12-01"


class ApiError(Exception):
    def __init__(self, status, body, path):
        self.status = status
        self.body = body
        self.path = path
        super().__init__(f"{status} on {path}: {str(body)[:300]}")


class Sprites:
    def __init__(self, token=None):
        self.token = token or os.environ["SPRITES_TOKEN"]

    # ---- low level -------------------------------------------------------
    def _req(self, method, path, body=None, raw=None, query=None, timeout=120,
             content_type="application/json"):
        url = API + path
        if query:
            url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        headers = {"Authorization": "Bearer " + self.token, "Sprites-Api-Version": VERSION}
        data = None
        if raw is not None:
            data = raw
            headers["Content-Type"] = content_type
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, method=method, headers=headers, data=data)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ctype = r.headers.get("Content-Type", "")
                text = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = text
            raise ApiError(e.code, parsed, path)
        if not text:
            return None
        if "ndjson" in ctype:
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        try:
            return json.loads(text)
        except Exception:
            # some endpoints answer NDJSON without the header
            lines = [l for l in text.splitlines() if l.strip()]
            try:
                return [json.loads(l) for l in lines]
            except Exception:
                return text

    @staticmethod
    def _last(events):
        """Return the final event of a stream, or the object itself."""
        if isinstance(events, list):
            return events[-1] if events else None
        return events

    # ---- sprites ---------------------------------------------------------
    def list(self):
        out = self._req("GET", "/sprites")
        return out.get("sprites", []) if isinstance(out, dict) else out

    def get(self, name):
        return self._req("GET", f"/sprites/{name}")

    def exists(self, name):
        try:
            self.get(name)
            return True
        except ApiError as e:
            if e.status == 404:
                return False
            raise

    def create(self, name, labels=None, config=None):
        body = {"name": name}
        if labels:
            body["labels"] = labels
        if config:
            body["config"] = config
        return self._req("POST", "/sprites", body=body, timeout=300)

    def delete(self, name):
        return self._req("DELETE", f"/sprites/{name}", timeout=300)

    def update(self, name, body):
        return self._req("PUT", f"/sprites/{name}", body=body, timeout=300)

    def add_labels(self, name, labels):
        return self.update(name, {"add_labels": labels})

    def set_labels(self, name, labels):
        return self.update(name, {"labels": labels})

    def set_spend_limit(self, name, dollars):
        cents = int(round(float(dollars) * 100))
        return self.update(name, {"spend_limit": {"amount_cents": cents}})

    def set_url(self, name, service="http", public=True):
        body = {"url_settings": {"public": public}}
        return self._req("PUT", f"/sprites/{name}", body=body)

    def suspend(self, name):
        return self._req("POST", f"/sprites/{name}/suspend", body={}, timeout=120)

    # ---- exec and files --------------------------------------------------
    def exec(self, name, command=None, argv=None, timeout_ms=60000, env=None, dir=None, user=None):
        body = {"timeout_ms": timeout_ms}
        if command is not None:
            body["command"] = command
        else:
            body["argv"] = argv
        if env:
            body["env"] = env
        if dir:
            body["dir"] = dir
        if user:
            body["user"] = user
        events = self._req("POST", f"/sprites/{name}/exec", body=body,
                           timeout=timeout_ms / 1000 + 90)
        out, err, status = [], [], None
        for ev in events or []:
            t = ev.get("type")
            if t == "stdout":
                out.append(ev.get("data", ""))
            elif t == "stderr":
                err.append(ev.get("data", ""))
            elif t == "exec":
                status = ev.get("exit_status")
                if "stdout" in ev and not out:
                    out.append(ev["stdout"])
                if "stderr" in ev and not err:
                    err.append(ev["stderr"])
            elif t == "error":
                err.append(json.dumps(ev))
        return {"exit": status, "stdout": "".join(out), "stderr": "".join(err), "events": events}

    def write_file(self, name, path, content, mode=None):
        data = content.encode() if isinstance(content, str) else content
        q = {"path": path, "mkdirParents": "true"}
        if mode:
            q["mode"] = mode
        return self._req("PUT", f"/sprites/{name}/fs/write", raw=data, query=q,
                         content_type="application/octet-stream", timeout=300)

    # ---- services --------------------------------------------------------
    def put_service(self, name, service, port, shell=None, argv=None, protocol="http",
                    description=None, restart="always", cwd=None, env=None, desired="running"):
        process = {}
        if shell:
            process["shell"] = shell
        if argv:
            process["argv"] = argv
        if cwd:
            process["cwd"] = cwd
        if env:
            process["env"] = env
        body = {"endpoint": {"port": port, "protocol": protocol}, "process": process,
                "restart": restart, "desired_state": desired}
        if description:
            body["description"] = description
        return self._req("PUT", f"/sprites/{name}/services/{service}", body=body, timeout=120)

    def services(self, name):
        return self._req("GET", f"/sprites/{name}/services")

    def service_logs(self, name, service):
        return self._req("GET", f"/sprites/{name}/services/{service}/logs")

    def restart_service(self, name, service):
        return self._req("POST", f"/sprites/{name}/services/{service}/restart", body={})

    # ---- network policy --------------------------------------------------
    def set_policy(self, name, rules):
        return self._req("POST", f"/sprites/{name}/policy/network", body={"rules": rules}, timeout=300)

    def get_policy(self, name):
        return self._req("GET", f"/sprites/{name}/policy/network")

    def delete_policy(self, name):
        return self._req("DELETE", f"/sprites/{name}/policy/network", timeout=300)

    def policy_audit(self, name, since_ms=None, until_ms=None):
        return self._req("GET", f"/sprites/{name}/policy/network/audit",
                         query={"since_ms": since_ms, "until_ms": until_ms})

    DENY_ALL = [{"domain": "*", "action": "deny"}]

    # ---- checkpoints and forks ------------------------------------------
    def checkpoint(self, name, cid=None, comment=None):
        body = {}
        if cid:
            body["id"] = cid
        if comment:
            body["comment"] = comment
        return self._req("POST", f"/sprites/{name}/checkpoint", body=body, timeout=300)

    def checkpoints(self, name):
        out = self._req("GET", f"/sprites/{name}/checkpoints")
        return out.get("checkpoints", out) if isinstance(out, dict) else out

    def latest_checkpoint(self, name, prefix=None):
        """Newest checkpoint id by creation time, optionally among ids starting with prefix."""
        cps = [c for c in (self.checkpoints(name) or []) if not prefix or str(c.get("id", "")).startswith(prefix)]
        cps.sort(key=lambda c: c.get("create_time") or c.get("created_at") or "")
        return cps[-1]["id"] if cps else None

    def restore(self, name, cid):
        return self._req("POST", f"/sprites/{name}/restore", body={"id": cid}, timeout=300)

    def fork(self, source, cid, new_name, ephemeral=False, retries=6):
        body = {"id": cid, "new_sprite_name": new_name}
        if ephemeral:
            body["ephemeral_disk"] = True
        for attempt in range(retries):
            try:
                return self._req("POST", f"/sprites/{source}/fork", body=body, timeout=300)
            except ApiError as e:
                code = e.body.get("code") if isinstance(e.body, dict) else None
                if "idempotency_conflict" not in str(e.body) and (e.status in (409, 429) or code == "fork_source_busy"):
                    time.sleep(3 * (attempt + 1))
                    continue
                raise
        raise ApiError(409, {"code": "fork_source_busy"}, f"/sprites/{source}/fork")

    # ---- grants ----------------------------------------------------------
    def grants(self):
        out = self._req("GET", "/service-grants")
        return out.get("grants", out.get("data", out)) if isinstance(out, dict) else out

    def create_grant(self, gid, service, source_labels, target_labels, description=None):
        body = {"id": gid, "service_name": service,
                "source": {"labels_all": source_labels},
                "target": {"labels_all": target_labels}}
        if description:
            body["description"] = description
        return self._req("POST", "/service-grants", body=body)

    def delete_grant(self, service, gid):
        return self._req("DELETE", f"/service-grants/{service}/{gid}")

    def discovery(self, name):
        return self._req("GET", f"/sprites/{name}/discovery")

    # ---- automations -----------------------------------------------------
    def put_automation(self, name, auto, cron, timezone, argv=None, after="sleep_if_woken", timeout=600):
        body = {"when": {"type": "cron", "expression": cron, "timezone": timezone}, "enabled": True}
        if argv:
            body["action"] = {"type": "exec", "argv": argv, "after": after, "timeout": timeout}
        else:
            body["action"] = {"type": "wake"}
        return self._req("PUT", f"/sprites/{name}/automations/{auto}", body=body)

    # ---- connectors ------------------------------------------------------
    def connections(self):
        out = self._req("GET", "/oauth/connections")
        return out.get("connections", []) if isinstance(out, dict) else out

    # ---- tokens ----------------------------------------------------------
    def mint_token(self, description, ttl, name_prefix=None, max_sprites=None, privileges=None):
        body = {"description": description, "ttl": ttl}
        if name_prefix:
            body["name_prefix"] = name_prefix
        if max_sprites is not None:
            body["max_sprites"] = max_sprites
        if privileges:
            body["privileges"] = privileges
        return self._req("POST", "/tokens", body=body)


def wait_http(sprites, name, port, path="/", tries=30, delay=2):
    """Poll a service inside the Sprite until it answers."""
    for _ in range(tries):
        r = sprites.exec(name, f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 5 http://127.0.0.1:{port}{path}", timeout_ms=15000)
        if r["stdout"].strip() in ("200", "204", "301", "302"):
            return True
        time.sleep(delay)
    return False
