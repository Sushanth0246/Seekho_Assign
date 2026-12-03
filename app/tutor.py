"""The teaching logic: what the student is asked next. Correct values stay on the server."""
import json
import re

from . import checker, llm
from .samples import SAMPLES

LANGUAGES = ["English", "Hinglish", "Hindi", "Kannada", "Tamil", "Telugu"]
RUNGS = ["nudge", "example", "choice", "blank", "handoff"]

FALLBACK = {
    "mistake": "one step needs another look",
    "nudge": "Compare this line with the one above it. What exactly changed, and which rule allows that change?",
    "example": "Check a rule with small numbers first.\n2(5 - 1) = 8, so expand it both ways and see which way also gives 8.",
    "choice": None,
    "blank": None,
    "teach_back": "In your own words, what will you check next time at this kind of step?",
}


# ---------------------------------------------------------------- leak guard
def leaks_answer(text, session):
    """Does a hint contain a correct, informative equation about this question (or a root)?
    A heuristic safety net on top of the prompt instructions, not a proof."""
    if not session["verified"]:
        return bool(re.search(r"(final answer|answer is)", text, re.I))
    squash = lambda t: re.sub(r"\s", "", t)
    own = {squash(part) for line in session["givens"] + session["lines"]
           for part in [line, *re.split(r"\bor\b|\band\b|,", line)]}
    pattern = r"[0-9A-Za-z()+\-*/^. √²]*=[0-9A-Za-z()+\-*/^. √²=]*"
    return any(_run_leaks(raw, own, squash, session) for raw in re.findall(pattern, text))


def _run_leaks(raw, own, squash, session):
    """Try the run of text with surrounding words peeled off, longest first."""
    for chunk in re.split(r"\bor\b|\band\b", raw):
        words = chunk.split()[:40]
        spans = sorted(((i, j) for i in range(len(words)) for j in range(i + 1, len(words) + 1)),
                       key=lambda p: p[0] - p[1])
        for i, j in spans:
            piece = " ".join(words[i:j]).strip(" .")
            if "=" not in piece:
                continue
            if squash(piece) in own:
                break
            try:
                parsed = checker.parse_line(piece)
                for sides in parsed[0][0:1]:
                    for side in sides:
                        checker.evaluate(side, session["solutions"][0])
                if not re.search(r"[A-Za-z]", piece):
                    break
                # a single root of a two-root equation is still a leak
                for found in checker.claimed_values(piece):
                    if any(all(k in s and abs(s[k] - v) < 1e-6 for k, v in found.items())
                           for s in session["solutions"]):
                        return True
                if (checker.line_holds(piece, session["solutions"], session["rejected"])
                        and not checker.is_empty_statement(piece, session["solutions"])):
                    return True
                break  # the longest readable reading is the one that counts
            except checker.Unreadable:
                continue
    return False


def safe_coach(coach, session):
    """Keep only hint parts that are well formed and do not leak."""
    clean = dict(FALLBACK)
    for key in ("mistake", "nudge", "example", "blank", "teach_back"):
        value = coach.get(key)
        if isinstance(value, str) and value.strip() and not leaks_answer(value, session):
            clean[key] = value.strip()
    choice = coach.get("choice")
    if (isinstance(choice, dict) and isinstance(choice.get("options"), list)
            and isinstance(choice.get("correct"), int) and 0 <= choice["correct"] < len(choice["options"])):
        text = " ".join(str(v) for v in [choice.get("question"), choice.get("why"), *choice["options"]])
        if not leaks_answer(text, session):
            clean["choice"] = choice
    return clean


# ---------------------------------------------------------------- building a session
def diagnose(session, formal_lines):
    """Find the first line that stops being true."""
    for index, line in enumerate(formal_lines):
        if not line:
            continue
        try:
            if not checker.line_holds(str(line), session["solutions"], session["rejected"]):
                return index
        except checker.Unreadable:
            continue
    return None


def new_session(question, lines, language="English", sample=None):
    if language not in LANGUAGES:
        language = "English"
    if sample:
        data = SAMPLES[sample]
        question, lines, language = data["question"], data["lines"], "English"
        analysis = dict(data["analysis"], lines=data["lines"])
    else:
        analysis = llm.ask_json(llm.ANALYSE_PROMPT.format(
            question=question, lines=json.dumps(lines, ensure_ascii=False)))

    formal = analysis.get("lines") or []
    formal = list(formal[:len(lines)]) + [None] * (len(lines) - len(formal))

    session = {
        "question": question, "lines": lines, "formal": formal, "language": language,
        "sample": sample, "givens": [str(g) for g in analysis.get("givens") or []],
        "solutions": [], "rejected": [], "verified": False,
        "accepted": [], "pinned": set(), "level": 0, "misses": 0, "spot_misses": 0,
        "log": [], "broken": None, "phase": "spot",
    }

    # Trust the model's values only if they really satisfy the question.
    try:
        solutions = checker.numeric_solutions(analysis.get("solutions") or [])
        rejected = checker.numeric_solutions(analysis.get("rejected") or [])
        if analysis.get("kind") == "values" and checker.satisfies_givens(solutions, session["givens"]):
            for extra in checker.extra_roots(session["givens"], solutions, rejected):
                solutions.append({**solutions[0], **extra})
            session.update(solutions=solutions, rejected=rejected, verified=True)
    except (checker.Unreadable, AttributeError, TypeError):
        pass

    session["answer_vars"] = {str(v).replace("θ", "theta") for v in analysis.get("answer_vars") or []} or {
        k for s in session["solutions"] for k in s}

    if session["verified"]:
        session["broken"] = diagnose(session, formal)
        for index, line in enumerate(formal[:session["broken"]]):
            if line:
                try:
                    session["pinned"] |= checker.pinned_variables(str(line), session["solutions"])
                except checker.Unreadable:
                    pass
    else:
        suspected = analysis.get("suspected_line")
        if isinstance(suspected, int) and 1 <= suspected <= len(lines):
            session["broken"] = suspected - 1

    _open(session)
    return session


def _say(session, text, tone="tutor"):
    session["log"].append({"from": tone, "text": text})


def _open(session):
    broken = session["broken"]
    if broken is None:
        finished = session["verified"] and session["answer_vars"] <= session["pinned"]
        if finished:
            session["phase"] = "done"
            _say(session, "Every line holds and you reached the answer. Well done!", "good")
        else:
            session["phase"] = "fix"
            session["coach"] = dict(FALLBACK, nudge="What can you do to this last line to get closer to what the question asks?")
            _say(session, "I couldn't find a broken line. If you haven't finished, write your next line.")
        return

    focus = f"The first wrong line is line {broken + 1}: {session['lines'][broken]}"
    if session["sample"]:
        coach = SAMPLES[session["sample"]]["coach"]
    else:
        try:
            coach = llm.ask_json(llm.COACH_PROMPT.format(
                question=session["question"], lines=json.dumps(session["lines"], ensure_ascii=False),
                focus=focus, language=session["language"]))
        except llm.ModelError:
            coach = {}
    session["coach"] = safe_coach(coach, session)

    test = _build_test(session)
    if test:
        session["test"] = test
        session["phase"] = "test"
        _say(session, f"Don't take my word for anything. Test your own answer: put {test['name']} = "
                      f"{test['shown']} into the left side of the question, {test['left']}. What number do you get?")
    else:
        _say(session, "Something breaks along the way. Tap the line where you think it happened.")


def _build_test(session):
    """Offer 'try your own answer' when the student ended with a wrong value."""
    if not session["verified"] or len(session["givens"]) != 1:
        return None
    for line in reversed(session["formal"]):
        for found in checker.claimed_values(str(line)) if line else []:
            if len(found) != 1:
                continue
            (name, value), = found.items()
            if any(name in s and abs(s[name] - value) < 1e-6 for s in session["solutions"] + session["rejected"]):
                continue
            try:
                left, right = checker.parse_line(session["givens"][0])[0][0][:2]
                lv = checker.evaluate(left, {name: value})
                rv = checker.evaluate(right, {name: value})
            except checker.Unreadable:
                return None
            if abs(lv - rv) < 1e-6:
                return None
            return {"name": name, "shown": f"{value:g}", "left": left, "right": right, "lv": lv, "rv": rv, "tries": 0}
        if checker.claimed_values(str(line)) if line else []:
            break
    return None


# ---------------------------------------------------------------- student actions
def act(session, kind, value):
    if session["phase"] == "done" and kind != "explain":
        return
    if kind == "test" and session["phase"] == "test":
        _do_test(session, str(value))
    elif kind == "spot" and session["phase"] == "spot":
        _do_spot(session, int(value))
    elif kind == "fix" and session["phase"] == "fix":
        _do_fix(session, str(value).strip())
    elif kind == "choice" and session["phase"] == "fix":
        _do_choice(session, int(value))
    elif kind == "stuck":
        _do_stuck(session)
    elif kind == "explain" and session["phase"] == "done" and str(value).strip():
        session["explanation"] = str(value).strip()[:500]
        _say(session, session["explanation"], "student")
        _say(session, "Saved in your own words. Read it once before your next question of this kind.", "good")


def _do_test(session, text):
    test = session["test"]
    try:
        number = checker.evaluate(text, {})
    except checker.Unreadable:
        _say(session, "Type just the number you get.")
        return
    _say(session, text, "student")
    if abs(number - test["lv"]) > 1e-6:
        test["tries"] += 1
        if test["tries"] < 2:
            _say(session, f"Not quite. Replace every {test['name']} with ({test['shown']}) and work brackets first.")
            return
        _say(session, f"Let's do this part together: the left side comes to {test['lv']:g}.")
    else:
        _say(session, "Your arithmetic is right.", "good")
    right = (f"The right side is {test['right']}."
             if not re.search(r"[A-Za-z]", test["right"])
             else f"The right side, {test['right']}, comes to {test['rv']:g}.")
    _say(session, f"{right} The two sides don't match, so {test['name']} = {test['shown']} can't be correct. "
                  "Now tap the line where you think it broke.")
    session["phase"] = "spot"


def _do_spot(session, index):
    if not 0 <= index < len(session["lines"]):
        return
    broken = session["broken"]
    _say(session, f"I think it is line {index + 1}.", "student")
    if index == broken:
        _say(session, "You found it yourself. That is the hardest part.", "good")
    else:
        session["spot_misses"] += 1
        if session["spot_misses"] < 2:
            where = "further down" if index < broken else "higher up"
            reason = "That line still holds." if index < broken else "That line may look wrong, but the trouble started earlier."
            _say(session, f"{reason} Look {where}.")
            return
        _say(session, f"Here it is: line {broken + 1}. Finding it is a skill, and it gets easier.")
    _start_fix(session)


def _start_fix(session):
    session["phase"] = "fix"
    _say(session, session["coach"]["nudge"])
    _say(session, f"Rewrite line {session['broken'] + 1} the way you now think it should be.")


def _do_fix(session, text):
    if not text:
        return
    _say(session, text, "student")
    previous = session["lines"][:session["broken"]] if session["broken"] is not None else session["lines"]
    squash = lambda s: re.sub(r"\s", "", s)
    if squash(text) in {squash(s) for s in previous + session["accepted"]}:
        _say(session, "You already have that line. Take it one step further.")
        return
    if session["verified"]:
        try:
            correct = checker.line_holds(text, session["solutions"], session["rejected"])
            if correct and checker.is_empty_statement(text, session["solutions"]):
                _say(session, "That is true for any number, so it doesn't move us forward.")
                return
        except checker.Unreadable as exc:
            _say(session, f"{exc}. Try typing it like: 2x + 3 = 7, or x = 1 or x = 4")
            return
        if correct:
            session["pinned"] |= checker.pinned_variables(text, session["solutions"])
        finished = correct and session["answer_vars"] <= session["pinned"]
        feedback = None
        if not correct and _only_part_of_answer(session, text):
            feedback = "What you wrote can be true, but it isn't the whole story. Is there another case?"
    else:
        verdict = llm.ask_json(llm.JUDGE_PROMPT.format(
            question=session["question"], lines=session["lines"], accepted=session["accepted"],
            new=json.dumps(text), language=session["language"]))
        correct = verdict.get("correct") is True
        finished = correct and verdict.get("finished") is True
        feedback = str(verdict.get("feedback") or "")
        if leaks_answer(feedback, session):
            feedback = None

    if not correct:
        session["misses"] += 1
        _say(session, feedback or "That line doesn't hold yet.")
        _climb(session)
        return
    session["accepted"].append(text)
    session["misses"] = 0
    if finished:
        session["phase"] = "done"
        _say(session, "That is it. You repaired it and reached the answer yourself.", "good")
        _say(session, session["coach"]["teach_back"])
    else:
        _say(session, "That line holds. What comes next?", "good")


def _only_part_of_answer(session, text):
    claimed = checker.claimed_values(text)
    return bool(claimed) and len(session["solutions"]) > 1 and all(
        any(all(k in s and abs(s[k] - v) < 1e-6 for k, v in found.items()) for s in session["solutions"])
        for found in claimed)


def _climb(session):
    """Each miss gives a different kind of help, not the same hint louder."""
    coach = session["coach"]
    while session["level"] < len(RUNGS) - 1:
        session["level"] += 1
        rung = RUNGS[session["level"]]
        if rung == "example":
            _say(session, "Watch the same rule on different numbers:\n" + coach["example"])
        elif rung == "choice" and coach["choice"]:
            _say(session, "Let's shrink the problem. Answer this small one:\n" + coach["choice"]["question"])
        elif rung == "blank" and coach["blank"]:
            _say(session, "Here is the shape of your line. Fill the gap and type the whole line:\n" + coach["blank"])
        elif rung == "handoff":
            session["handoff"] = _teacher_note(session)
            _say(session, "It is completely fine to still be unsure. I have written a note for your teacher so you "
                          "can ask about exactly this. You can also copy the example onto paper and try once more.")
        else:
            continue
        return
    _say(session, "Go slowly: look at the example again, then try the line one more time.")


def _teacher_note(session):
    broken = session["broken"]
    where = f"line {broken + 1}: {session['lines'][broken]}" if broken is not None else "finishing the solution"
    return (f"Question: {session['question']}\nStuck at {where}\n"
            f"Likely difficulty: {session['coach']['mistake']}\nHints tried: {session['level']}")


def _do_choice(session, picked):
    choice = session["coach"].get("choice")
    if not choice or RUNGS[session["level"]] != "choice" or not 0 <= picked < len(choice["options"]):
        return
    _say(session, str(choice["options"][picked]), "student")
    if picked == choice["correct"]:
        _say(session, f"Yes. {choice.get('why', '')} Now use the same idea on your own line.", "good")
    else:
        _say(session, "Not that one.")
        _climb(session)


def _do_stuck(session):
    _say(session, "I'm stuck.", "student")
    if session["phase"] == "test":
        test = session["test"]
        _say(session, f"That's okay. The left side comes to {test['lv']:g} and the right side to {test['rv']:g}. "
                      "They don't match. Tap the line where you think it broke.")
        session["phase"] = "spot"
    elif session["phase"] == "spot":
        _say(session, f"No problem. It is line {session['broken'] + 1}. Let's work on why.")
        _start_fix(session)
    elif session["phase"] == "fix":
        _climb(session)


# ---------------------------------------------------------------- what the browser may see
def view(session):
    """Only safe fields. Solutions, correct options and formal lines are never sent."""
    revealed = session["phase"] in ("fix", "done")
    broken = session["broken"]
    lines = []
    for i, text in enumerate(session["lines"]):
        status = "plain"
        if revealed:
            status = "ok" if broken is None or i < broken else ("broken" if i == broken else "stale")
        lines.append({"text": text, "status": status})
    choice = session.get("coach", {}).get("choice")
    show_choice = session["phase"] == "fix" and choice and RUNGS[session["level"]] == "choice"
    return {
        "question": session["question"], "lines": lines, "accepted": session["accepted"],
        "phase": session["phase"], "verified": session["verified"], "log": session["log"],
        "level": session["level"], "options": choice["options"] if show_choice else None,
        "handoff": session.get("handoff"), "explained": bool(session.get("explanation")),
    }
