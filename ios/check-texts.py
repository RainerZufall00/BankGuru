"""Every German text of the app needs an English one in English.swift: python3 ios/check-texts.py"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
ENGLISH = HERE / "MoneanderKit/Sources/MoneanderKit/English.swift"
# Names of colours and headers, and the instructions for the model, which exist in both languages.
NO_TEXT = {"Petrol", "Marked", "Peach", "Moneander", "PIN", "Set-Cookie", "Cookie", "Content-Type", "Location", "Accept-Language",
           "X-Requested-With", "Geldeingang", "Ausgabe", "Von", "An", "Money received", "Money spent", "From", "To"}  # fmt: skip


def literals(code: str, start: int = 0):
    """The one-line strings of some Swift code, as (what is before, text with {0} for the first value), also those inside values."""
    i = start
    while i < len(code):
        if code.startswith("//", i):
            i = code.find("\n", i) % (len(code) + 1)
        elif code.startswith('"""', i):
            i = code.index('"""', i + 3) + 3
        elif code[i] != '"':
            i += 1
        else:
            text, values, begin, i = "", 0, i, i + 1
            while code[i] != '"':
                if code.startswith("\\(", i):
                    end = closing(code, i + 2)
                    yield from literals(code[i + 2 : end])
                    text, values, i = text + f"{{{values}}}", values + 1, end + 1
                elif code[i] == "\\":
                    text, i = text + code[i : i + 2], i + 2
                else:
                    text, i = text + code[i], i + 1
            i += 1
            yield code[:begin], text


def closing(code: str, i: int) -> int:
    """Where the bracket ends that is open at i"""
    depth = 1
    while depth:
        if code[i] == '"':
            i += 1
            while code[i] != '"':
                i = closing(code, i + 2) + 1 if code.startswith("\\(", i) else i + (2 if code[i] == "\\" else 1)
        depth += {"(": 1, ")": -1}.get(code[i], 0)
        i += 1
    return i - 1


def looks_german(text: str) -> bool:
    return text not in NO_TEXT and bool(re.search(r"[äöüßÄÖÜ„]|^[A-Z][a-zäöüß]{2}|[a-zäöüß]{3,} [a-zäöüß]|^[a-z]{3,}lich$", text))


def main() -> int:
    english = dict(re.findall(r'^ +"(.+?)": "(.+?)",$', ENGLISH.read_text(), re.MULTILINE))
    used, problems = set(), []
    files = [*HERE.glob("Moneander/**/*.swift"), *HERE.glob("MoneanderKit/Sources/**/*.swift")]
    for path in files:
        if path.name in ("English.swift", "Texts.swift"):
            continue
        code = path.read_text()
        if "MoneanderKit" not in path.parts and "tr(" in code and "import MoneanderKit" not in code:
            problems.append(f"import MoneanderKit is missing in {path.name}")
        for before, text in literals(code):
            line = f"{path.name}: {text}"
            # Format.count(n, "Umsatz", "Umsätze") translates both itself.
            if re.search(r'(\btr\(|\bcount\([^"\n]*,\s*("[^"\n]*",\s*)?)$', before):
                used.add(text)
                if text not in english:
                    problems.append(f"no English text for {line}")
                elif sorted(re.findall(r"\{\d\}", text)) != sorted(re.findall(r"\{\d\}", english[text])):
                    problems.append(f"other values in English for {line}")
            elif looks_german(text):
                problems.append(f"not in tr(): {line}")
    problems += [f"not used any more: {text}" for text in english if text not in used]
    print("\n".join(problems) or f"{len(used)} texts, all in both languages")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
