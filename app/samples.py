"""Two fixed students used by the automated tests (not shown in the UI). They skip the AI calls (pre-written analysis and hints) so the
tutoring logic can be tested without an API key. The line checking is the real code."""

SAMPLES = {
    "riya": {
        "label": "Riya: quick learner",
        "question": "Solve: x^2 - 5x + 6 = 0",
        "lines": ["x^2 - 5x + 6 = 0", "x^2 - 2x - 3x + 6 = 0", "x(x - 2) - 3(x - 2) = 0",
                  "(x - 2)(x - 3) = 0", "x = -2 or x = 3"],
        "analysis": {
            "kind": "values", "givens": ["x^2 - 5x + 6 = 0"], "solutions": [{"x": "2"}, {"x": "3"}],
            "rejected": [], "answer_vars": ["x"], "suspected_line": 5,
        },
        "coach": {
            "mistake": "sign slip taking roots",
            "nudge": "In your last line, what value of x would make the bracket (x - 2) equal to zero?",
            "example": "(y - 7)(y + 4) = 0\ny - 7 = 0 gives y = 7\ny + 4 = 0 gives y = -4",
            "choice": {"question": "If (m - 9) = 0, what is m?", "options": ["9", "-9", "0"], "correct": 0,
                       "why": "Only 9 - 9 gives zero."},
            "blank": "x = ___ or x = 3",
            "teach_back": "In your own words: how do you get a value of x from a bracket that equals zero?",
        },
    },
    "arjun": {
        "label": "Arjun: stays confused",
        "question": "Solve: 3(x - 4) = 2x + 5",
        "lines": ["3(x - 4) = 2x + 5", "3x - 4 = 2x + 5", "3x - 2x = 5 + 4", "x = 9"],
        "analysis": {
            "kind": "values", "givens": ["3(x - 4) = 2x + 5"], "solutions": [{"x": "17"}],
            "rejected": [], "answer_vars": ["x"], "suspected_line": 2,
        },
        "coach": {
            "mistake": "bracket only partly multiplied",
            "nudge": "The 3 stands outside the bracket. Which terms inside did it reach in your line 2?",
            "example": "5(y - 2) means five groups of (y - 2)\n= 5*y - 5*2\n= 5y - 10",
            "choice": {"question": "Which is equal to 4(a - 3)?", "options": ["4a - 3", "4a - 12", "a - 12"],
                       "correct": 1, "why": "The 4 multiplies both a and 3."},
            "blank": "3x - ___ = 2x + 5",
            "teach_back": "Explain to a friend what a number outside a bracket does.",
        },
    },
}
