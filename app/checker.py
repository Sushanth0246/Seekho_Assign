"""Deterministic maths checking. No AI in this file.

Idea: if we know values that satisfy the ORIGINAL question, every correct line of
working must still be true for those values. The first line that is not true is
where the thinking broke.
"""
import ast
import math
import random
import re

def _degrees(f):
    return lambda angle: f(math.radians(angle))  # Class 10 angles are in degrees


FUNCS = {"sqrt": math.sqrt, "sin": _degrees(math.sin), "cos": _degrees(math.cos), "tan": _degrees(math.tan),
         "cosec": _degrees(lambda a: 1 / math.sin(a)), "sec": _degrees(lambda a: 1 / math.cos(a)),
         "cot": _degrees(lambda a: math.cos(a) / math.sin(a))}
TRIG = "cosec|sin|cos|tan|sec|cot"
CONSTS = {"pi": math.pi}
WORDS = set(FUNCS) | set(CONSTS) | {"theta", "alpha", "beta"}


class Unreadable(ValueError):
    """The text could not be understood as maths."""


# ---------------------------------------------------------------- parsing
def _tokens(text, known):
    text = (text.replace("²", "^2").replace("³", "^3").replace("−", "-").replace("–", "-")
            .replace("×", "*").replace("÷", "/").replace("√", "sqrt").replace("π", "pi")
            .replace("θ", " theta ").replace("°", " ").replace("^", "**"))
    # sin^2 30  ->  (sin(30))^2
    text = re.sub(rf"({TRIG})\s*\*\*\s*2\s*(\([^()]*\)|\d+|theta|[A-Za-z])", r"(\1(\2))**2", text)
    text = re.sub(rf"({TRIG})(?=[A-Za-z])", r"\1 ", text)  # sinA -> sin A
    out, pos = [], 0
    pattern = re.compile(r"\s*(\d+\.?\d*|\.\d+|\*\*|[A-Za-z]+|[()+\-*/])")
    while pos < len(text.rstrip()):
        m = pattern.match(text, pos)
        if not m:
            raise Unreadable(f"I can't read '{text[pos:].strip()[:10]}'")
        tok, pos = m.group(1), m.end()
        if tok.isalpha() and tok not in WORDS and tok not in known:
            out.extend(tok)  # "ab" means a*b
        else:
            out.append(tok)
    return out


def _to_python(text, known=()):
    """Turn school notation (5x, 3(x-4), sqrt9) into a Python expression."""
    toks = _tokens(text, set(known))
    out = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if out:
            prev = out[-1]
            ends_value = prev == ")" or (prev[-1].isalnum() or prev[-1] == ".") and prev not in FUNCS
            starts_value = tok == "(" or tok[0].isalnum() or tok[0] == "."
            if ends_value and starts_value:
                out.append("*")
        out.append(tok)
        # sqrt9 / sqrt x  ->  sqrt(9)
        if tok in FUNCS and i + 1 < len(toks) and toks[i + 1] != "(":
            out.extend(["(", toks[i + 1], ")"])
            i += 1
        i += 1
    return " ".join(out)


def _eval(node, env):
    """Walk a restricted syntax tree. We never call eval() on user text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in CONSTS:
            return CONSTS[node.id]
        raise Unreadable(f"I don't know what '{node.id}' stands for in this question")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand, env)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, env), _eval(node.right, env)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return a / b
        if isinstance(node.op, ast.Pow) and abs(b) <= 12 and abs(a) <= 1e6:
            return a ** b
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in FUNCS and len(node.args) == 1 and not node.keywords):
        return FUNCS[node.func.id](_eval(node.args[0], env))
    raise Unreadable("That uses maths I can't check yet")


def evaluate(expr, env):
    if len(expr) > 200:
        raise Unreadable("That line is too long")
    try:
        tree = ast.parse(_to_python(expr, env), mode="eval")
        value = _eval(tree.body, env)
    except Unreadable:
        raise
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
        raise Unreadable("I couldn't work that expression out")
    if isinstance(value, complex) or not math.isfinite(value):
        raise Unreadable("That doesn't give a real number")
    return value


def parse_line(line):
    """A line becomes a list of alternatives ('or'), each a list of equations ('and').
    Each equation is a list of sides, so chains like D = 25 - 24 = 1 work."""
    text = line.strip().rstrip(".;").replace("θ", "theta")
    text = re.sub(r"^(∴|=>|⇒|so,?\s|therefore,?\s|hence,?\s)\s*", "", text, flags=re.I)
    if "±" in text or "+-" in text:
        text = text.replace("+-", "±")
        text = text.replace("±", "+") + " or " + text.replace("±", "-")
    alternatives = []
    for chunk in re.split(r"\bor\b", text):
        parts = [p for p in re.split(r",|;|\band\b", chunk) if p.strip()]
        names = [p.split("=")[0].strip() for p in parts]
        # "x = 2, x = 3" means either; "x = 2, y = 3" means both
        if len(parts) > 1 and len(set(names)) == 1:
            alternatives.extend([[p] for p in parts])
        else:
            alternatives.append(parts)
    parsed = []
    for alt in alternatives:
        equations = []
        for eq in alt:
            sides = [s.strip() for s in eq.split("=")]
            if len(sides) < 2 or not all(sides):
                raise Unreadable("Write it as an equation, with something on both sides of '='")
            equations.append(sides)
        if not equations:
            raise Unreadable("Write an equation")
        parsed.append(equations)
    return parsed


# ---------------------------------------------------------------- truth tests
def _close(a, b, loose):
    tol = 2e-3 if loose else 1e-7
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _is_loose(line):
    return bool(re.search(r"\d\.\d|22\s*/\s*7", line))


def _alt_true(alt, env, loose):
    for sides in alt:
        values = [evaluate(s, env) for s in sides]
        if not all(_close(values[0], v, loose) for v in values[1:]):
            return False
    return True


def _assignments(parsed):
    """If an alternative is just 'var = number' parts, return them, else None."""
    result = []
    for alt in parsed:
        found = {}
        for sides in alt:
            name = sides[0]
            if not re.fullmatch(r"[A-Za-z]|theta|alpha|beta", name):
                return None
            try:
                found[name] = evaluate(sides[-1], {})
            except Unreadable:
                return None
        result.append(found)
    return result


def line_holds(line, solutions, rejected=()):
    """True/False if we can check the line against every solution. Raises Unreadable."""
    parsed = parse_line(line)
    loose = _is_loose(line)
    for env in solutions:
        outcomes = []
        for alt in parsed:
            try:
                outcomes.append(_alt_true(alt, env, loose))
            except Unreadable as exc:
                outcomes.append(exc)
        if True not in outcomes:
            problems = [o for o in outcomes if isinstance(o, Unreadable)]
            if problems:
                raise problems[0]
            return False
    # Final-answer lines must not invent extra values (x = 2 or x = 3 or x = 7).
    claimed = _assignments(parsed)
    if claimed and len(claimed) > 1:
        allowed = list(solutions) + list(rejected)
        for found in claimed:
            if not any(all(k in e and _close(e[k], v, loose) for k, v in found.items()) for e in allowed):
                return False
    return True


def is_empty_statement(line, solutions):
    """Catches '0 = 0' or 'x = x': true for any value, so it shows no progress."""
    parsed = parse_line(line)
    rng = random.Random(7)
    names = sorted({k for env in solutions for k in env})
    for _ in range(4):
        env = {k: rng.uniform(11, 97) for k in names}
        try:
            if not any(_alt_true(alt, env, False) for alt in parsed):
                return False
        except Unreadable:
            return False
    return True


def pinned_variables(line, solutions):
    """Which variables does this line state a final value for, correctly?"""
    claimed = _assignments(parse_line(line))
    if not claimed:
        return set()
    names = set(claimed[0])
    for found in claimed[1:]:
        names &= set(found)
    pinned = set()
    for name in names:
        values = [f[name] for f in claimed]
        loose = _is_loose(line)
        if all(any(name in e and _close(e[name], v, loose) for v in values) for e in solutions):
            pinned.add(name)
    return pinned


def claimed_values(line):
    try:
        return _assignments(parse_line(line)) or []
    except Unreadable:
        return []


# ---------------------------------------------------------------- trusting the model's values
def numeric_solutions(variables_values):
    """Convert {'x': '(3+sqrt(5))/2'} into floats."""
    out = []
    for item in variables_values:
        out.append({str(k).replace("θ", "theta"): evaluate(str(v), {}) for k, v in item.items()})
    return out


def satisfies_givens(solutions, givens):
    if not solutions or not givens:
        return False
    try:
        return all(line_holds(g, [env]) for g in givens for env in solutions)
    except Unreadable:
        return False


def extra_roots(givens, solutions, rejected):
    """For a one-unknown algebraic equation, search for roots the model forgot."""
    names = {k for env in solutions for k in env}
    if len(names) != 1 or len(givens) != 1 or re.search(rf"{TRIG}|θ", givens[0]):
        return []
    name = names.pop()
    try:
        sides = parse_line(givens[0])[0][0]
    except Unreadable:
        return []

    def f(v):
        try:
            return evaluate(sides[0], {name: v}) - evaluate(sides[1], {name: v})
        except Unreadable:
            return None

    known = [e[name] for e in list(solutions) + list(rejected) if name in e]
    found = []
    step, v = 0.25, -200.13
    prev = f(v)
    while v < 200:
        v += step
        cur = f(v)
        if prev is not None and cur is not None and prev * cur < 0:
            lo, hi = v - step, v
            for _ in range(60):
                mid = (lo + hi) / 2
                fm, flo = f(mid), f(lo)
                if fm is None or flo is None:
                    break
                lo, hi = (lo, mid) if flo * fm <= 0 else (mid, hi)
            root = (lo + hi) / 2
            value = f(root)
            if abs(root - round(root, 6)) < 1e-7:
                root = round(root, 6)
            # a sign change across a pole (like 1/x) is not a root
            if value is not None and abs(value) < 1e-5 and not any(abs(root - k) < 1e-4 for k in known):
                found.append({name: root})
                known.append(root)
        prev = cur
    return found
