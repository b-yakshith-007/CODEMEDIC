"""Project analysis without executing any uploaded code."""
import ast, io, re, math, zipfile, urllib.request
from collections import Counter

EXT = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
       ".java": "Java", ".c": "C", ".cpp": "C++", ".html": "HTML", ".css": "CSS", ".sql": "SQL", ".md": "Markdown"}
SKIP = ("node_modules/", "venv/", ".git/", "dist/", "build/", "__pycache__/")
MAX_ZIP, MAX_FILE, MAX_FILES = 8_000_000, 100_000, 150

def read_zip(data):
    """Read source files in memory. Nothing is extracted to disk; secret files are ignored."""
    if len(data) > MAX_ZIP: raise ValueError("ZIP is larger than 8 MB.")
    try: z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile: raise ValueError("This is not a valid ZIP file.")
    files = {}
    for i in z.infolist():
        name = i.filename
        ext = "." + name.rsplit(".", 1)[-1].lower()
        if i.is_dir() or ext not in EXT or i.file_size > MAX_FILE or any(s in name for s in SKIP): continue
        files[name] = z.read(i).decode("utf-8", "replace")
        if len(files) >= MAX_FILES: break
    if not files: raise ValueError("No supported source files found.")
    root = next(iter(files)).split("/")[0] + "/"
    if all(n.startswith(root) for n in files): files = {n[len(root):]: t for n, t in files.items()}
    return files

def fetch_github(url):
    m = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?", url.strip())
    if not m: raise ValueError("Use a public link like https://github.com/owner/repo")
    link = f"https://codeload.github.com/{m[1]}/{m[2]}/zip/HEAD"
    try:
        with urllib.request.urlopen(link, timeout=30) as r: data = r.read(MAX_ZIP + 1)
    except OSError: raise ValueError("Could not download that repository.")
    return read_zip(data)

def parse(files):
    """Functions, classes, imports and calls for each file."""
    info = {}
    for name, text in files.items():
        f = {"lang": EXT["." + name.rsplit(".", 1)[-1].lower()], "lines": len(text.splitlines()),
             "funcs": [], "classes": [], "imports": [], "calls": {}, "routes": []}
        if name.endswith(".py"):
            try: tree = ast.parse(text)
            except (SyntaxError, ValueError): tree = None
            for n in ast.walk(tree) if tree else []:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    f["funcs"].append({"name": n.name, "line": n.lineno, "args": [a.arg for a in n.args.args],
                                       "doc": ast.get_docstring(n) or ""})
                    f["calls"][n.name] = sorted({c.func.id for c in ast.walk(n) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)})
                    for d in n.decorator_list:
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ("route", "get", "post", "put", "delete") \
                           and d.args and isinstance(d.args[0], ast.Constant):
                            f["routes"].append(f"{d.func.attr.upper()} {d.args[0].value} -> {n.name}()")
                elif isinstance(n, ast.ClassDef): f["classes"].append(n.name)
                elif isinstance(n, ast.Import): f["imports"] += [a.name for a in n.names]
                elif isinstance(n, ast.ImportFrom): f["imports"] += [n.module or ""] + [a.name for a in n.names]
        elif f["lang"] in ("JavaScript", "TypeScript", "Java"):
            for m in re.finditer(r"function\s+(\w+)\s*\(|(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", text):
                f["funcs"].append({"name": m[1] or m[2], "line": text[:m.start()].count("\n") + 1, "args": [], "doc": ""})
            f["classes"] = re.findall(r"\bclass\s+(\w+)", text)
            f["imports"] = re.findall(r"""(?:from|require\()\s*['"]([^'"]+)['"]|^import\s+([\w.]+);""", text, re.M)
            f["imports"] = [a or b for a, b in f["imports"]]
        info[name] = f
    return info

def graph(info):
    """Edges between files (imports) and between functions (calls)."""
    stem = {n.rsplit("/", 1)[-1].rsplit(".", 1)[0]: n for n in info}
    deps = sorted({(n, stem[k]) for n, f in info.items() for i in f["imports"]
                   for k in [re.split(r"[./]", i.rstrip("/"))[-1]] if k in stem and stem[k] != n})
    known = {x["name"] for f in info.values() for x in f["funcs"]}
    calls = sorted({(a, b) for f in info.values() for a, cs in f["calls"].items() for b in cs if b in known and a != b})
    return {"files": list(info), "deps": deps, "calls": calls}

def bugs(files, review):
    out = []
    for name, text in files.items():
        if name.endswith(".py"): out += [f"{name}: {x}" for x in review(text) if "docstring" not in x]
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"(api_key|password|secret|token)\s*=\s*['\"][^'\"]{6,}", line, re.I): out.append(f"{name}: Line {i}: possible hard-coded secret.")
            if re.search(r"\beval\(|innerHTML\s*=", line): out.append(f"{name}: Line {i}: eval or innerHTML can be unsafe.")
    return out[:60]

def documentation(name, info):
    md = [f"# {name}", "", "## Files"] + [f"- `{n}` ({f['lang']}, {f['lines']} lines)" for n, f in info.items()]
    routes = [r for f in info.values() for r in f["routes"]]
    if routes: md += ["", "## API routes"] + [f"- {r}" for r in routes]
    md += ["", "## Functions"]
    for n, f in info.items():
        md += [f"- `{x['name']}({', '.join(x['args'])})` in {n}: {x['doc'].splitlines()[0] if x['doc'] else 'no description'}" for x in f["funcs"]]
    return "\n".join(md)

def test_stubs(info):
    out = ["import pytest", "# Skeletons: complete the arguments and expected values."]
    for n, f in info.items():
        if not n.endswith(".py"): continue
        for x in f["funcs"]:
            if x["name"].startswith(("_", "test")): continue
            out += ["", f"def test_{x['name']}():", f"    # {n}: {x['name']}({', '.join(x['args'])})",
                    "    # cases: normal input, empty input, wrong type, very large value", "    pytest.skip('not written yet')"]
    return "\n".join(out)

def questions(info, interview=False):
    targets = sorted(((n, x) for n, f in info.items() for x in f["funcs"] if not x["name"].startswith("_")),
                     key=lambda t: (-len(info[t[0]]["calls"].get(t[1]["name"], [])), t[0], t[1]["line"]))[:8]
    forms = (["How would {f}() in {n} behave with a million inputs, and how would you improve it?",
              "What security or error cases should {f}() in {n} handle?",
              "Why did you design {f}() in {n} this way? Name one alternative."] if interview else
             ["What does {f}() in {n} do, and why is it needed?",
              "Explain the input, steps and output of {f}() in {n}.",
              "What happens if {f}() in {n} receives invalid or empty input?"])
    qs = [{"question": forms[i % 3].format(f=x["name"], n=n), "file": n, "func": x["name"]} for i, (n, x) in enumerate(targets)]
    return qs or [{"question": f"Explain the purpose of {n}.", "file": n, "func": ""} for n in list(info)[:5]]

def snippet(files, info, file, func, size=40):
    start = next((x["line"] for x in info[file]["funcs"] if x["name"] == func), 1)
    return "\n".join(files[file].splitlines()[start - 1:start - 1 + size])

def words(t):
    return [w for w in re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", t).lower()) if len(w) > 2]

def rubric(answer, code):
    """Rough offline score out of 10: code terms, reasoning and detail. Not a measure of true understanding."""
    a, c = words(answer), set(words(code)) - {"def", "return", "for", "the", "and", "self", "not"}
    relevance = min(5, len(set(a) & c))
    reasoning = min(3, sum(w in {"because", "when", "then", "returns", "checks", "raises", "therefore", "otherwise"} for w in set(a)))
    detail = min(2, len(a) // 12)
    score = relevance + reasoning + detail if relevance else 0
    return {"score": score, "feedback": f"Code terms {relevance}/5, reasoning {reasoning}/3, detail {detail}/2."}

def retrieve(files, question, k=3):
    chunks = [(n, "\n".join(t.splitlines()[i:i + 30])) for n, t in files.items() for i in range(0, len(t.splitlines()), 30)]
    docs = [Counter(words(n + " " + b)) for n, b in chunks]
    df = Counter(w for d in docs for w in d)
    q = set(words(question))
    scored = sorted(((sum((1 + math.log(d[w])) * math.log((1 + len(docs)) / df[w]) for w in q if d[w]) / math.sqrt(sum(d.values()) or 1), i)
                     for i, d in enumerate(docs)), reverse=True)
    return [chunks[i] for s, i in scored[:k] if s > 0]
