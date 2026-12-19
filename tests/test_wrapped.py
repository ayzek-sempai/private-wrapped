"""Unit tests for the pure helpers in wrapped.py (standard library only).

Run:  python -m unittest discover -s tests
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wrapped  # noqa: E402


class ParseMessage(unittest.TestCase):
    def test_conventional_type_and_scope(self):
        m = wrapped.parse_message("feat(dashboard): key figures on real data\n\nbody")
        self.assertEqual(m["type"], "feat")
        self.assertEqual(m["scope"], "dashboard")

    def test_breaking_bang_and_no_scope(self):
        m = wrapped.parse_message("fix!: drop the old endpoint")
        self.assertEqual((m["type"], m["scope"]), ("fix", None))

    def test_unknown_prefix_is_not_a_type(self):
        self.assertIsNone(wrapped.parse_message("Phase 2: rollout")["type"])
        self.assertIsNone(wrapped.parse_message("hello: world")["type"])
        self.assertIsNone(wrapped.parse_message("Merge pull request #12 from x/y")["type"])

    def test_type_is_case_insensitive(self):
        self.assertEqual(wrapped.parse_message("Docs: readme")["type"], "docs")

    def test_one_character_headline(self):
        self.assertEqual(wrapped.parse_message("a")["one_char"], "a")
        self.assertEqual(wrapped.parse_message("  A \n\nmore text")["one_char"], "A")
        self.assertEqual(wrapped.parse_message("ab")["one_char"], "")
        self.assertEqual(wrapped.parse_message("")["one_char"], "")

    def test_coauthors_drop_emails_and_dedupe(self):
        msg = ("feat: x\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
               "co-authored-by: Jane Doe <jane@example.com>\n"
               "Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>")
        self.assertEqual(wrapped.parse_message(msg)["coauthors"],
                         [{"name": "Claude Opus 5.5", "ai": True}, {"name": "Jane Doe", "ai": False}])

    def test_coauthor_without_email(self):
        self.assertEqual(wrapped.parse_message("x\n\nCo-authored-by: Bob")["coauthors"], [{"name": "Bob", "ai": False}])

    def test_ai_decided_by_email_while_it_is_still_known(self):
        co = wrapped.parse_message("x\n\nCo-authored-by: Claude <noreply@anthropic.com>\nCo-authored-by: Claude Martin <cm@example.com>")["coauthors"]
        self.assertEqual(co, [{"name": "Claude", "ai": True}, {"name": "Claude Martin", "ai": False}])

    def test_crlf_trailers_and_breaking_scope(self):
        m = wrapped.parse_message("feat(api)!: drop v1\r\n\r\nCo-authored-by: GitHub Copilot <x@users.noreply.github.com>\r\n")
        self.assertEqual((m["type"], m["scope"]), ("feat", "api"))
        self.assertEqual(m["coauthors"], [{"name": "GitHub Copilot", "ai": True}])

    def test_never_returns_email_anywhere(self):
        m = wrapped.parse_message("x\n\nCo-authored-by: <ghost@example.com>")
        self.assertNotIn("@", json.dumps(m))


class IsAi(unittest.TestCase):
    def test_known_assistants(self):
        for n in ("Claude Sonnet 5.5", "Claude Code", "GitHub Copilot", "copilot-swe-agent[bot]", "Cursor Agent", "Devin AI", "aider (gpt-4o)", "Gemini Code Assist"):
            self.assertTrue(wrapped.is_ai(n), n)

    def test_humans_with_assistant_first_names(self):
        for n in ("Jane Doe", "Claudette Smith", "Marcus Aider-Jones", "Claude Martin", "Jules Verne", "Devin Park", "Gemini Rossi", "Copilot-fan Bob", "Claude"):
            self.assertFalse(wrapped.is_ai(n), n)

    def test_email_decides_bare_names(self):
        self.assertTrue(wrapped.is_ai("Claude", "noreply@anthropic.com"))
        self.assertTrue(wrapped.is_ai("Jules", "161369871+google-labs-jules[bot]@users.noreply.github.com"))
        self.assertTrue(wrapped.is_ai("Copilot", "198982749+Copilot@users.noreply.github.com"))
        self.assertFalse(wrapped.is_ai("Claude", "claude@example.com"))


class LinesQuery(unittest.TestCase):
    def test_builds_aliases_and_maps_back(self):
        items = [("me/app", "a" * 40), ("me/app", "b" * 40), ("org/api", "c" * 40)]
        q, index = wrapped.lines_query(items)
        self.assertIn('repository(owner: "me", name: "app")', q)
        self.assertIn('object(oid: "' + "c" * 40 + '")', q)
        self.assertEqual(len(index), 3)
        self.assertEqual(sorted(index.values()), sorted(items))

    def test_oid_with_trailing_newline_is_rejected(self):
        q, index = wrapped.lines_query([("me/app", "a" * 40 + "\n")])
        self.assertEqual(index, {})

    def test_rejects_bad_oid_and_escapes_names(self):
        q, index = wrapped.lines_query([('me/a"b', "z" * 40), ('me/x"y', "d" * 40)])
        self.assertEqual(len(index), 1)            # the non-hex oid is dropped
        self.assertIn('name: "x\\"y"', q)           # quotes stay inside the string literal


class Redirects(unittest.TestCase):
    def _follow(self, to):
        import urllib.request
        req = urllib.request.Request("https://api.github.com/repos/a/b", headers={"Authorization": "Bearer secret"})
        return wrapped.SameHostRedirect().redirect_request(req, None, 301, "Moved", {}, to)

    def test_token_kept_on_same_host(self):
        self.assertEqual(self._follow("https://api.github.com/repositories/1").get_header("Authorization"), "Bearer secret")

    def test_token_dropped_on_other_host(self):
        self.assertIsNone(self._follow("https://elsewhere.example/x").get_header("Authorization"))


class FakeClient:
    def __init__(self, answer):
        self.answer, self.queries = answer, []

    def graphql(self, query, variables=None):
        self.queries.append(query)
        return self.answer(query) if callable(self.answer) else self.answer


class FetchLines(unittest.TestCase):
    def test_maps_answers_back_to_commits(self):
        commits = [{"repo": "me/app", "oid": "a" * 40}, {"repo": "me/app", "oid": "b" * 40}]
        fake = FakeClient({"r0": {"c0": {"additions": 5, "deletions": 1}, "c1": None}})
        wrapped.fetch_lines(fake, commits)
        self.assertEqual((commits[0]["add"], commits[0]["del"]), (5, 1))
        self.assertEqual((commits[1]["add"], commits[1]["del"]), (None, None))

    def test_errors_only_reply_leaves_lines_unknown(self):
        commits = [{"repo": "me/app", "oid": "c" * 40}]
        wrapped.fetch_lines(FakeClient(None), commits)
        self.assertEqual((commits[0]["add"], commits[0]["del"]), (None, None))

    def test_batches(self):
        commits = [{"repo": "me/app", "oid": f"{k:040x}"} for k in range(wrapped.LINES_BATCH + 5)]
        fake = FakeClient({})
        wrapped.fetch_lines(fake, commits)
        self.assertEqual(len(fake.queries), 2)


class Payload(unittest.TestCase):
    def setUp(self):
        self.data = wrapped.demo_data(2026)

    def test_demo_is_deterministic(self):
        # "generated" is a wall-clock stamp, so it can differ by a second between two calls
        def stable(d):
            return json.dumps({k: v for k, v in d.items() if k != "generated"}, sort_keys=True)

        self.assertEqual(stable(self.data), stable(wrapped.demo_data(2026)))

    def test_shape(self):
        d = self.data
        for key in ("login", "year", "generated", "repos", "commits", "prs", "types", "scopes", "coauthors", "calendar", "years", "newRepos"):
            self.assertIn(key, d)
        nrepos = len(d["repos"])
        for c in d["commits"]:
            self.assertEqual(len(c), 9)
            self.assertTrue(0 <= c[0] < nrepos)
            self.assertTrue(c[1].startswith("2026-"))
        for p in d["prs"]:
            self.assertEqual(len(p), 6)

    def test_demo_has_no_commits_after_today(self):
        import datetime as dt
        today = dt.date.today().isoformat()
        d = wrapped.demo_data(dt.date.today().year)
        self.assertFalse([c for c in d["commits"] if c[1][:10] > today])

    def test_no_emails_in_payload(self):
        self.assertNotRegex(json.dumps(self.data), r"[\w.+-]+@[\w-]+\.[\w.]+")

    def test_embed_escapes_every_angle_bracket(self):
        html = wrapped.embed("<script>/*__DATA__*/null</script>", {"x": "</script><!--<b>"}, fonts_css="")
        self.assertNotIn("</script><", html)
        self.assertNotIn("<!--", html)
        self.assertIn("\\u003c/script>", html)

    def test_embed_data_cannot_reach_the_font_slot(self):
        tpl = "<style>/*__FONTS__*/</style><script>/*__DATA__*/null</script>"
        html = wrapped.embed(tpl, {"t": "/*__FONTS__*/"}, fonts_css="FONTCSS")
        self.assertEqual(html.count("FONTCSS"), 1)
        self.assertIn('"t":"/*__FONTS__*/"', html)


class Parity(unittest.TestCase):
    """tests/parity.json is also checked against web/collect.js (tests/web.test.mjs), so the two stay in step."""

    @classmethod
    def setUpClass(cls):
        cls.p = json.loads((Path(__file__).parent / "parity.json").read_text(encoding="utf-8"))

    def test_messages(self):
        for case in self.p["messages"]:
            self.assertEqual(wrapped.parse_message(case["in"]), case["out"], case["in"])

    def test_ai(self):
        for case in self.p["ai"]:
            self.assertEqual(wrapped.is_ai(case["name"], case["email"]), case["out"], case)

    def test_lines_query(self):
        q, idx = wrapped.lines_query([tuple(i) for i in self.p["lines"]["items"]])
        self.assertEqual(q, self.p["lines"]["query"])
        self.assertEqual({k: list(v) for k, v in idx.items()}, self.p["lines"]["index"])

    def test_payload(self):
        i = self.p["payload"]["in"]
        got = wrapped.build_payload("octo", "Octo Cat", 2026, i["commits"], i["prs"], 3, i["repos"],
                                    [["2026-01-01", 2]], {"2026": 9}, [["2026-01-01T00:00:00Z", 0, 1]])
        got.pop("generated")
        self.assertEqual(json.loads(json.dumps(got)), self.p["payload"]["out"])


if __name__ == "__main__":
    unittest.main()
