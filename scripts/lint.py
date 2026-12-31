"""Project lint rules for mistakes that `blood lint` cannot catch.

Usage: lint.py [DIRECTORY]

Add a rule: write a function that takes the parsed files and yields Finding, decorate it
with @rule, cover it in check-lint.py and add it to "Enforced rules" in AGENTS.md.

lint-baseline.json lists accepted findings, each with a reason. An entry that no longer
matches fails too, so the list can only shrink unless someone adds to it on purpose.
"""
from collections import defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys

RULES = {}


@dataclass
class Token:
    kind: str
    text: str
    line: int


@dataclass
class Finding:
    key: str
    file: str
    line: int
    message: str


@dataclass
class Source:
    name: str
    tokens: list
    structs: list = field(default_factory=list)


def rule(name):
    def register(check):
        RULES[name] = check
        return check
    return register


RAW = re.compile(r'r(#*)"')
WORD = re.compile(r"[A-Za-z_]\w*")
NUMBER = re.compile(r"\d\w*")
SYMBOL = re.compile(r"==|!=|=>|->|<=|>=|&&|\|\||\?\?|\.\.")


def text_end(source, at):
    """Return the index after a quoted text that starts at `at`, across ${...} parts."""
    at += 1
    while source[at] != '"':
        if source[at] == "\\":
            at += 2
        elif source.startswith("${", at):
            at, depth = at+2, 1
            while depth:
                if source[at] == '"':
                    at = text_end(source, at)
                    continue
                depth += {"{": 1, "}": -1}.get(source[at], 0)
                at += 1
        else:
            at += 1
    return at+1


def tokenize(source):
    tokens, at = [], 0
    while at < len(source):
        kind, end = "symbol", at+1
        if source[at].isspace():
            at += 1
            continue
        if source.startswith("//", at):
            at = source.find("\n", at)
            if at < 0:
                break
            continue
        if raw := RAW.match(source, at):
            close = '"' + raw[1]
            kind, end = "raw", source.index(close, raw.end())+len(close)
        elif source[at] == '"':
            kind, end = "text", text_end(source, at)
        elif match := WORD.match(source, at):
            kind, end = "word", match.end()
        elif match := NUMBER.match(source, at):
            kind, end = "number", match.end()
        elif match := SYMBOL.match(source, at):
            end = match.end()
        tokens.append(Token(kind, source[at:end], source.count("\n", 0, at)+1))
        at = end
    return tokens


def block_end(tokens, at):
    """Return the index of the brace that closes the first one at or after `at`."""
    depth = 0
    for index in range(at, len(tokens)):
        depth += {"{": 1, "}": -1}.get(tokens[index].text, 0)
        if depth == 0 and tokens[index].text == "}":
            return index
    raise ValueError(f"line {tokens[at].line}: block is not closed")


def without_tests(tokens):
    kept, at = [], 0
    while at < len(tokens):
        if tokens[at].text == "test" and at+1 < len(tokens) and tokens[at+1].kind == "text":
            at = block_end(tokens, at)+1
        else:
            kept.append(tokens[at])
            at += 1
    return kept


def parse(path):
    source = Source(path.name, without_tests(tokenize(path.read_text())))
    tokens = source.tokens
    for at, token in enumerate(tokens[:-1]):
        if token.text == "struct" and tokens[at+1].kind == "word":
            start = next(i for i in range(at, len(tokens)) if tokens[i].text == "{")
            source.structs.append((tokens[at+1].text, start, block_end(tokens, start)))
    return source


def fixed_value(token):
    """Return the value of a text such as "ready". Prose and interpolation do not count."""
    value = token.text[1:-1]
    return value if token.kind == "text" and re.fullmatch(r"[A-Za-z][\w-]*", value) else None


def match_values(tokens, at):
    """Yield the fixed values matched by the arms of the block that opens at `at`."""
    depth, pattern = 0, True
    for token in tokens[at:block_end(tokens, at)]:
        if token.text in "{([":
            depth += 1
        elif token.text in "})]":
            depth -= 1
            pattern = pattern or (depth == 1 and token.text == "}")
        elif depth == 1 and token.text == ",":
            pattern = True
        elif depth == 1 and token.text in ("=>", "if"):
            pattern = False
        elif depth == 1 and pattern and (value := fixed_value(token)):
            yield value


# These name one thing out of an open set, even where the code singles out an example.
OPEN_FIELDS = {"id", "name", "title"}


@rule("text-enum")
def text_enum(sources):
    """A text field that the code compares with several fixed values should be an enum."""
    compared, assigned = defaultdict(set), defaultdict(set)
    # Struct literals do not count: they often hold sample data, such as a title.
    for source in sources:
        tokens = source.tokens
        for at in range(1, len(tokens)-2):
            name, operator, value = tokens[at:at+3]
            if name.kind != "word" or tokens[at-1].text != ".":
                continue
            if operator.text in ("==", "!=") and fixed_value(value):
                compared[name.text].add(fixed_value(value))
            elif operator.text == "{":
                start = at
                while tokens[start-1].text == "." and tokens[start-2].kind == "word":
                    start -= 2
                if tokens[start-1].text == "match":
                    compared[name.text].update(match_values(tokens, at+1))
            elif operator.text == "=" and fixed_value(value):
                assigned[name.text].add(fixed_value(value))
    for source in sources:
        for struct, start, end in source.structs:
            for at in range(start+1, end-1):
                name, colon, kind = source.tokens[at:at+3]
                if name.kind != "word" or colon.text != ":" or kind.text != "str" or name.text in OPEN_FIELDS:
                    continue
                values = compared[name.text] | assigned[name.text]
                if compared[name.text] and len(values) > 1:
                    yield Finding(f"{struct}.{name.text}", source.name, name.line,
                                  f"{struct}.{name.text} is text, but the code uses it as a fixed set: "
                                  f"{', '.join(sorted(values))}. Declare an enum, as WorkState in "
                                  "model.blood does, and convert text where it enters or leaves.")


def lint(directory):
    """Return the problems and the number of accepted findings."""
    sources = [parse(path) for path in sorted(directory.glob("*.blood"))]
    if not sources:
        return [f"{directory}: no .blood files"], 0
    path = directory/"lint-baseline.json"
    baseline = json.loads(path.read_text()) if path.exists() else {}
    problems = [f"{path.name}: unknown rule {name}" for name in baseline if name not in RULES]
    accepted = 0
    for name, check in RULES.items():
        reasons = dict(baseline.get(name, {}))
        found = set()
        for finding in check(sources):
            found.add(finding.key)
            if finding.key in reasons:
                accepted += 1
            else:
                problems.append(f"{finding.file}:{finding.line}: [{name}] {finding.message}")
        for key, reason in reasons.items():
            if key not in found:
                problems.append(f"{path.name}: [{name}] {key} no longer matches. Remove it.")
            elif not str(reason).strip():
                problems.append(f"{path.name}: [{name}] {key} needs a reason.")
    return problems, accepted


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    failures, known = lint(root)
    print("\n".join(failures) if failures else f"ok: {len(RULES)} project rule(s), {known} accepted")
    sys.exit(bool(failures))
