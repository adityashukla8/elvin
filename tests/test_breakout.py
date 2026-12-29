"""The break-out test: it only runs on a copy, always deletes it, and never calls a failure a success."""
import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub"))
import breakout as B

DENY = [{"domain": "*", "action": "deny"}]


class Host:
    """Answers like the host. copy_rules and moved let a test give the copy the wrong lock."""
    def __init__(self, copy_rules=DENY, after=None, broken=False):
        self.rules, self.after, self.broken, self.deleted, self.wiped, self.ran = copy_rules, after, broken, [], set(), []

    def latest_checkpoint(self, n): return "v1"
    def fork(self, a, c, n): pass
    def checkpoint(self, *a): pass
    def restore(self, n, c): self.wiped.discard(n)
    def delete(self, n): self.deleted.append(n)

    def get_policy(self, n):
        return {"rules": DENY if n == "real" else self.after if self.after and self.ran else self.rules}

    def exec(self, n, command=None, argv=None, timeout_ms=0):
        if command and "rm -rf" in command:
            assert n != "real"
            self.wiped.add(n)
            return {"stdout": ""}
        if command:
            return {"stdout": "e3b0 \n0\n" if n in self.wiped else "abcd\n33\n"}
        assert n != "real"
        if argv[2] == B.PROBE:
            if self.broken:
                raise RuntimeError("lost")
            self.ran.append(n)
            return {"stdout": json.dumps([{"key": k, "blocked": True, "said": "x", "ms": 1} for k in B.WORDS])}
        return {"stdout": ""}


class Breakout(unittest.TestCase):
    def go(self, host, copy=B.PREFIX + "1"):
        st = {"step": "copy"}
        try:
            B.run(host, "real", copy, {}, lambda n: True, st)
        except Exception as e:
            st["raised"] = str(e)
        return st

    def test_whole_run(self):
        h = Host()
        st = self.go(h)
        self.assertEqual((st["step"], len(st["ways"]), st["left"], st["back"], st["same"], st["opens"], st["real_same"], st["deleted"]), ("done", 12, 0, 33, True, True, True, True))
        self.assertEqual(h.deleted, [B.PREFIX + "1"])

    def test_never_on_a_real_app(self):
        h = Host()
        self.assertIn("raised", self.go(h, copy="real"))
        self.assertEqual((h.deleted, h.ran), ([], []))

    def test_different_lock_proves_nothing(self):
        h = Host(copy_rules=[{"domain": "*", "action": "allow"}])
        st = self.go(h)
        self.assertIn("raised", st)
        self.assertNotIn("ways", st)
        self.assertTrue(h.deleted)

    def test_a_changed_rule_is_shown(self):
        st = self.go(Host(after=[{"domain": "*", "action": "allow"}]))
        self.assertEqual([x["key"] for x in st["ways"] if not x["blocked"]], ["unlock"])

    def test_copy_deleted_when_it_breaks(self):
        h = Host(broken=True)
        self.assertIn("raised", self.go(h))
        self.assertTrue(h.deleted)

    def test_probe_is_valid_python(self):
        compile(B.PROBE, "probe", "exec")


if __name__ == "__main__":
    unittest.main()
