import json
import unittest
from unittest import mock

from app import checker, llm, tutor


def last(session):
    return session["log"][-1]["text"]


class CheckerTests(unittest.TestCase):
    roots = [{"x": 2.0}, {"x": 3.0}]

    def test_school_notation(self):
        self.assertEqual(checker.evaluate("3(4 - 1) + 2^2", {}), 13)
        self.assertAlmostEqual(checker.evaluate("2sqrt9", {}), 6)
        self.assertEqual(checker.evaluate("x² - 5x + 6", {"x": 2}), 0)

    def test_correct_and_wrong_lines(self):
        self.assertTrue(checker.line_holds("x(x-2) - 3(x-2) = 0", self.roots))
        self.assertTrue(checker.line_holds("x = 2, x = 3", self.roots))
        self.assertTrue(checker.line_holds("x = (5 ± 1)/2", self.roots))
        self.assertFalse(checker.line_holds("x = -2 or x = -3", self.roots))
        self.assertFalse(checker.line_holds("x = 2", self.roots))              # lost root
        self.assertFalse(checker.line_holds("x = 2 or x = 3 or x = 7", self.roots))  # invented root

    def test_trigonometry_in_degrees(self):
        value = [{"a": 1.0}]
        self.assertTrue(checker.line_holds("a = sin 30° + cos60", value))
        self.assertTrue(checker.line_holds("a = sin^2 30 + cos²30", value))
        self.assertTrue(checker.line_holds("a = 2 sin30 cos60 + 1/2", value))
        self.assertTrue(checker.line_holds("a = tan 45 = √3/√3", value))
        self.assertFalse(checker.line_holds("a = sin 60 + cos 60", value))
        self.assertTrue(checker.line_holds("2sinθ = 1", [{"theta": 30.0}]))
        self.assertTrue(checker.line_holds("θ = 30°", [{"theta": 30.0}]))
        self.assertFalse(checker.line_holds("θ = 60°", [{"theta": 30.0}]))
        self.assertEqual(checker.pinned_variables("θ = 60°", [{"theta": 60.0}]), {"theta"})
        self.assertTrue(checker.line_holds("sinA = 3/5", [{"A": 36.86989764584402}]))

    def test_chain_and_simultaneous(self):
        self.assertTrue(checker.line_holds("D = 25 - 24 = 1", [{"D": 1.0}]))
        self.assertTrue(checker.line_holds("x = 2, y = 3", [{"x": 2.0, "y": 3.0}]))

    def test_empty_statements(self):
        self.assertTrue(checker.is_empty_statement("x = x", self.roots))
        self.assertFalse(checker.is_empty_statement("x - 2 = 0 or x - 3 = 0", self.roots))

    def test_code_is_never_executed(self):
        for bad in ("__import__('os')", "open(1)", "x.__class__", "9^9^9"):
            with self.assertRaises(checker.Unreadable):
                checker.evaluate(bad, {"x": 1.0})

    def test_finds_root_the_model_forgot(self):
        extra = checker.extra_roots(["x^2 - 5x + 6 = 0"], [{"x": 2.0}], [])
        self.assertEqual(len(extra), 1)
        self.assertAlmostEqual(extra[0]["x"], 3)
        self.assertEqual(checker.extra_roots(["1/x = 2"], [{"x": 0.5}], []), [])


class QuickStudent(unittest.TestCase):
    def test_riya(self):
        s = tutor.new_session("", [], sample="riya")
        self.assertTrue(s["verified"])
        self.assertEqual(s["broken"], 4)
        self.assertEqual(s["phase"], "test")
        tutor.act(s, "test", "20")
        self.assertEqual(s["phase"], "spot")
        tutor.act(s, "spot", 4)
        self.assertEqual(s["phase"], "fix")
        tutor.act(s, "fix", "x = 2 or x = 3")
        self.assertEqual(s["phase"], "done")
        self.assertEqual(s["level"], 0)


class ConfusedStudent(unittest.TestCase):
    def test_arjun(self):
        s = tutor.new_session("", [], sample="arjun")
        self.assertEqual(s["broken"], 1)
        tutor.act(s, "stuck", None)           # skips the self-test
        tutor.act(s, "spot", 3)               # wrong line
        tutor.act(s, "spot", 2)               # wrong again, so the line is shown
        self.assertEqual(s["phase"], "fix")
        tutor.act(s, "fix", "3x - 7 = 2x + 5")
        self.assertEqual(s["level"], 1)       # worked example
        tutor.act(s, "fix", "3x - 1 = 2x + 5")
        self.assertEqual(s["level"], 2)       # smaller question
        self.assertEqual(len(tutor.view(s)["options"]), 3)
        tutor.act(s, "choice", 0)
        self.assertEqual(s["level"], 3)       # fill the gap
        self.assertIn("___", last(s))
        tutor.act(s, "stuck", None)
        self.assertEqual(s["level"], 4)       # teacher note
        self.assertIn("line 2", s["handoff"])
        # never given away, but the door stays open
        everything = json.dumps(tutor.view(s))
        self.assertNotIn("17", everything)
        self.assertNotIn("3x - 12", everything)
        tutor.act(s, "fix", "3x - 12 = 2x + 5")
        tutor.act(s, "fix", "x = 17")
        self.assertEqual(s["phase"], "done")

    def test_stuck_while_spotting(self):
        s = tutor.new_session("", [], sample="arjun")
        tutor.act(s, "stuck", None)
        tutor.act(s, "stuck", None)
        self.assertEqual(s["phase"], "fix")


class Safety(unittest.TestCase):
    def test_sample_hints_survive_the_guard(self):
        for name in ("riya", "arjun"):
            s = tutor.new_session("", [], sample=name)
            for key in ("nudge", "example", "blank", "choice"):
                self.assertNotEqual(s["coach"][key], tutor.FALLBACK[key], (name, key))

    def test_leaky_hints_are_blocked(self):
        s = tutor.new_session("", [], sample="arjun")
        for leak in ("So x = 17", "x = 17 hai", "Write 3x - 12 = 2x + 5 here", "उत्तर x = 17 है"):
            self.assertTrue(tutor.leaks_answer(leak, s), leak)
        for fine in ("5(y - 2) = 5y - 10", "Look at 3x - 4 = 2x + 5 again", "What does the 3 multiply?"):
            self.assertFalse(tutor.leaks_answer(fine, s), fine)

    def test_wrong_model_values_are_not_trusted(self):
        fake = {"kind": "values", "givens": ["x + 1 = 5"], "solutions": [{"x": "3"}],
                "lines": ["x = 3"], "suspected_line": 1}
        with mock.patch.object(llm, "ask_json", side_effect=[fake, {}]):
            s = tutor.new_session("Solve x + 1 = 5", ["x = 3"])
        self.assertFalse(s["verified"])
        self.assertEqual(s["broken"], 0)

    def test_live_path_with_a_fake_model(self):
        fake = {"kind": "values", "givens": ["2x + 3 = 11"], "solutions": [{"x": "4"}],
                "answer_vars": ["x"], "lines": ["2x + 3 = 11", "2x = 14", "x = 7"], "suspected_line": 2}
        coach = {"nudge": "The answer: x = 4", "mistake": "sign error"}
        with mock.patch.object(llm, "ask_json", side_effect=[fake, coach]):
            s = tutor.new_session("Solve 2x + 3 = 11", ["2x+3=11", "2x=14", "x=7"])
        self.assertTrue(s["verified"])
        self.assertEqual(s["broken"], 1)
        self.assertEqual(s["coach"]["nudge"], tutor.FALLBACK["nudge"])


if __name__ == "__main__":
    unittest.main()
