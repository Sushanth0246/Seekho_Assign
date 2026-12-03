# Break Point: find where your thinking broke

An AI maths tutor for Class 10. A student photographs a question and their attempt.
The app finds the first line where the reasoning breaks and helps **the student** repair it,
without printing the solution.

**Demo video :** [Demo Video](https://drive.google.com/file/d/10P0qHQSMdkbmUU4QIE83Pv-7ngywbfyT/view?usp=sharing)

## Setup

Needs Python 3.10 or newer. No packages to install.

```bash
git clone <your repo url>
cd <repo folder>
cp .env.example .env        # Windows: copy .env.example .env
# put your Gemini API key (free from Google AI Studio) in .env
python run.py               # or python3 run.py
```

Open http://127.0.0.1:8000. An API key is required.

Tests: `python -m unittest -v`

## Approach

Most tools answer "here is the solution". This one is built around three rules.

1. **Don't just say "wrong". Let the student see it.** The student first puts their own answer
   back into the question and watches the two sides disagree. Then they tap the line they
   think broke, before the app marks anything.
2. **Maths is judged by code, not by the model.** If values satisfy the original question, every
   correct line must be true for them. The first line that is not true is the break point.
   The model's values are used only after code confirms they satisfy the question.
3. **The answer is never sent to the browser.** Corrected lines typed by the student are checked
   on the server.

### Flow

```
photo -> AI transcribes (told never to correct) -> student confirms the reading
      -> AI rewrites lines in checkable notation -> code finds the first false line
      -> test your answer -> spot the line -> rewrite it -> explain it in your own words
```

### Quick student and confused student

| | What the app does |
|---|---|
| Gets it quickly | Self-test, spots the line, fixes it, explains the rule. No hints needed. |
| Stays confused | Question about the line -> same rule on other numbers -> a smaller multiple-choice question -> fill the gap -> note for a teacher. The answer is still not given. |

Each miss changes the *kind* of help instead of repeating the same hint louder.

### Code map

| File | Job |
|---|---|
| `app/checker.py` | Safe expression parser and line checking (never calls `eval`) |
| `app/tutor.py` | Teaching flow, hint ladder, answer-leak guard |
| `app/llm.py` | Gemini calls and prompts (reading, analysing and coaching are separate) |
| `app/server.py` | Standard-library web server |
| `static/` | UI in plain HTML, CSS and JavaScript |
| `tests/` | Checker, both students, leak guard, upload flow with a faked model |

## Limitations

- Calculation checking covers "find the value" questions (linear, quadratic, pairs of equations,
  formula substitution, and basic trigonometry in degrees). Proofs, geometry arguments and graphs fall back to the model's
  judgement, and the screen says so.
- Handwriting can be misread, which is why the student confirms the transcription.
- The AI's rewriting of a line could unintentionally change it.
- The leak guard is a heuristic: a hint phrased in words could still give something away.
- A student can still guess answers; there is no attempt limit.
- Interface labels are in English; only AI-written hints follow the chosen language.
- Sessions are held in memory, and this is a local prototype, not hardened for public hosting.
- On Google's free tier, uploads may be used to improve their products. Don't upload personal details.





