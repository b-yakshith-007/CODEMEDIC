import os, tempfile
os.environ["CODEMEDIC_DB"] = tempfile.mktemp(); os.environ.pop("ANTHROPIC_API_KEY", None)
import app as m
c = m.app.test_client()
def check(n, ok): print(("PASS " if ok else "FAIL ") + n); assert ok
bad = "def add(a, b):\n    return a - b"; t = "assert add(2, 3) == 5"
check("detects a failing test", not m.run_tests(bad, t)[0]["passed"])
check("stops an endless loop", m.run_tests("while True: pass", t)[0]["error"] == "Timed out")
check("static review finds issues", any("mutable" in x for x in m.review("def f(a=[]):\n    pass")))
check("empty input rejected", c.post("/api/check", json={}).status_code == 400)
check("repair without key explains why", c.post("/api/repair", json={"code": bad, "tests": t}).status_code == 503)
m.ask_model = lambda p: "def add(a, b):\n    return a + b"   # stand-in for the AI
check("repair loop verifies a fix (simulated AI)", m.repair(bad, t)[1][0]["passed"])
check("debug without code rejected", c.post("/api/ai/debug", json={"code": ""}).status_code == 400)
m.ask_model = lambda p: "The cause is an indexing mistake.\n\n```python\nprint(items[0])\n```"
debug_result = c.post("/api/ai/debug", json={"code": "print(items[1])", "error": "IndexError", "language": "English"})
check("AI debugger analyzes standalone code", debug_result.status_code == 200 and "cause" in debug_result.json["text"])

# project features
import io, zipfile, project as P
m.ask_model = lambda p: '{"score": 8, "feedback": "ok"}'
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    z.writestr("demo/app.py", "from store import total\ndef report(items):\n    return total(items)\n")
    z.writestr("demo/store.py", "def total(items):\n    return sum(items)\npassword = 'abc12345'\n")
    z.writestr("demo/.env", "SECRET=1")
r = c.post("/api/project", data={"zip": (io.BytesIO(b.getvalue()), "demo.zip")}).json
check("ZIP analyzed and secret file skipped", sorted(r["graph"]["files"]) == ["app.py", "store.py"])
check("dependency and call edges found", r["graph"]["deps"] == [["app.py", "store.py"]] and r["graph"]["calls"] == [["report", "total"]])
check("hard-coded secret flagged", any("secret" in x for x in r["bugs"]))
check("documentation and test skeletons made", "total(items)" in r["docs"] and "def test_total" in r["tests"])
q = c.post("/api/viva", json={"id": r["id"]}).json["questions"]
check("viva questions come from the code", q and q[0]["func"] in ("report", "total"))
a = c.post("/api/answer", json={"id": r["id"], **q[0], "answer": "It returns the total of the items because report calls total."}).json
check("answer scored by rubric", 0 < a["score"] <= 10)
check("weak or recent score on dashboard", len(c.get("/api/dashboard").json["scores"]) == 1)
check("chat finds relevant code", "store.py" in c.post("/api/ai/chat", json={"id": r["id"], "question": "total items"}).json["text"])
check("non-GitHub link rejected", c.post("/api/project", json={"url": "http://localhost/x"}).status_code == 400)
check("non-loopback clients rejected", c.get("/api/history", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403)
check("unexpected host rejected", c.get("/api/history", headers={"Host": "example.com"}).status_code == 403)
check("cross-origin API request rejected", c.get("/api/history", headers={"Origin": "https://example.com"}).status_code == 403)
check("same-origin API request allowed", c.get("/api/history", headers={"Origin": "http://localhost"}).status_code == 200)

old_default_limit = m.RATE_LIMITS["default"]
m.RATE_LIMIT_STATE.clear()
m.RATE_LIMITS["default"] = (1, 60)
first = c.get("/api/history", environ_overrides={"REMOTE_ADDR": "127.0.0.2"})
second = c.get("/api/history", environ_overrides={"REMOTE_ADDR": "127.0.0.2"})
m.RATE_LIMITS["default"] = old_default_limit
m.RATE_LIMIT_STATE.clear()
check("API rate limit returns 429 and Retry-After", first.status_code == 200 and
      second.status_code == 429 and second.headers.get("Retry-After", "").isdigit())
