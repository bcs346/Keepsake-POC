"""Static checks on the frontend JS (no browser)."""
import glob, os, re

JS = os.path.join(os.path.dirname(__file__), "..", "static", "js")


def _top_level(args: str) -> str:
    out, depth = [], 0
    for ch in args:
        if ch in "([{":
            depth += 1
        if ch in ")]}":
            depth -= 1
        out.append(ch if depth == 0 else " ")
    return "".join(out)


def test_native_append_never_gets_a_possible_null():
    """Element.append/replaceChildren turn null into the text "null" ("nullnull" showed under Ask answers).
    Conditional children must go through h() (which skips null) or be filtered first."""
    bad = []
    for f in glob.glob(os.path.join(JS, "*.js")):
        s = open(f, encoding="utf-8").read()
        for m in re.finditer(r"\.(append|replaceChildren|prepend|before|after)\(", s):
            i, depth, j = m.end(), 1, m.end()
            while depth and j < len(s):
                depth += {"(": 1, ")": -1}.get(s[j], 0)
                j += 1
            args = s[i:j - 1]
            if args.startswith("...") and ".filter(Boolean)" in args:
                continue
            if re.search(r":\s*null\b|\|\|\s*null\b", _top_level(args)):
                bad.append(f"{os.path.basename(f)}:{s.count(chr(10), 0, m.start()) + 1}")
    assert not bad, bad


def test_every_called_export_is_imported():
    # Merges can drop a name from an import line while a call site survives (feed.js lost `api` on 12/3); the browser only
    # finds out when that code path runs. For each module's exported functions, any other module calling one must import it.
    exports = {}
    for path in glob.glob(os.path.join(JS, "*.js")):
        src = open(path, encoding="utf-8").read()
        exports[os.path.basename(path)] = set(re.findall(r"^export (?:async )?function (\w+)", src, re.M))
    missing = []
    for path in glob.glob(os.path.join(JS, "*.js")):
        name = os.path.basename(path)
        src = open(path, encoding="utf-8").read()
        imported = {n.strip().split(" as ")[-1] for grp in re.findall(r"import \{([^}]*)\} from", src) for n in grp.split(",")}
        local = set(re.findall(r"function (\w+)", src)) | set(re.findall(r"(?:const|let|var) (\w+)", src))
        for mod, names in exports.items():
            if mod == name:
                continue
            for fn in names:
                if re.search(rf"(?<![\w.]){fn}\(", src) and fn not in imported and fn not in local:
                    missing.append(f"{name} calls {fn}() from {mod} without importing it")
    assert not missing, missing
