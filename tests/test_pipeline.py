"""End-to-end pipeline, brief, import, and hygiene checks."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: F401

import unittest

from orca_governor import __version__
from orca_governor.brief import seal, synthesize
from orca_governor.cli import main
from orca_governor.models import fingerprint
from orca_governor.pipeline import check_expect, load_case, run_case

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    def test_blocked_and_passed_fixtures(self):
        for name in ("blocked_case.json", "passed_case.json"):
            case = load_case(ROOT / "examples" / "fixtures" / name)
            result = run_case(case)
            problems = check_expect(case, result)
            self.assertEqual(problems, [], problems)
            self.assertFalse(result["route"].broadcast)
            self.assertLess(len(result["route"].selected), len(case["roles"]))

        blocked = run_case(load_case(ROOT / "examples" / "fixtures" / "blocked_case.json"))
        self.assertFalse(blocked["gate"].committed)
        self.assertEqual(blocked["state"].state_version, 4)
        self.assertEqual(blocked["state"].facts, {})
        self.assertEqual(blocked["unverified_brief"].status, "REFUSED")
        self.assertEqual(blocked["unverified_brief"].text, "")
        codes = {code for item in blocked["triage"].items for code in item.reason_codes}
        self.assertIn("not_full_text", codes)
        self.assertIn("stale", codes)
        self.assertIn("conflicting_claim", codes)
        self.assertIn("hash_mismatch", codes)

        passed = run_case(load_case(ROOT / "examples" / "fixtures" / "passed_case.json"))
        self.assertEqual(passed["brief"].status, "FROZEN")
        self.assertIn("The published quota-example limit is 12 units.", passed["brief"].text)
        self.assertNotIn("40 units", passed["brief"].text)
        self.assertEqual(passed["brief"].claims, ("The published quota-example limit is 12 units.",))
        self.assertEqual(passed["state"].state_version, 5)
        self.assertEqual(passed["state"].facts["quota_example_limit"], 12)

    def test_demo_script_and_module(self):
        self.assertEqual(main(["demo", "--root", str(ROOT)]), 0)
        completed = subprocess.run(
            [sys.executable, str(ROOT / "examples" / "run_demo.py")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
        self.assertIn("assurance BLOCK", completed.stdout)
        self.assertIn("assurance PASS", completed.stdout)
        self.assertIn("gate refused", completed.stdout)
        self.assertIn("gate committed", completed.stdout)
        self.assertIn("brief FROZEN", completed.stdout)


class BriefTests(unittest.TestCase):
    def test_length_cap_version_tamper_and_unverified_inputs(self):
        artifact = seal(
            artifact_id="brief-1",
            state_version=5,
            claims=["The published quota-example limit is 12 units."],
            evidence_ids=["ev-primary"],
        )
        brief = synthesize([artifact], state_version=5, max_chars=500, verified={"ev-primary"})
        self.assertEqual(brief.status, "FROZEN")
        bullets = [line[2:] for line in brief.text.splitlines() if line.startswith("- ")]
        self.assertEqual(bullets, list(artifact.claims))

        exact = synthesize([artifact], state_version=5, max_chars=len(brief.text), verified={"ev-primary"})
        self.assertEqual(exact.status, "FROZEN")
        over = synthesize([artifact], state_version=5, max_chars=len(brief.text) - 1, verified={"ev-primary"})
        self.assertEqual(over.reason_codes, ("length_cap",))
        self.assertEqual(over.text, "")

        mismatch = synthesize([artifact], state_version=4, max_chars=500, verified={"ev-primary"})
        self.assertEqual(mismatch.reason_codes, ("version_mismatch",))

        tampered = seal(
            artifact_id="brief-1",
            state_version=5,
            claims=["The published quota-example limit is 12 units."],
            evidence_ids=["ev-primary"],
        )
        tampered = type(tampered)(
            tampered.artifact_id,
            tampered.state_version,
            tampered.claims,
            tampered.evidence_ids,
            "0" * 64,
        )
        refused = synthesize([tampered], state_version=5, max_chars=500, verified={"ev-primary"})
        self.assertEqual(refused.reason_codes, ("tampered_artifact",))

        hidden = synthesize([artifact], state_version=5, max_chars=500, verified=set())
        self.assertEqual(hidden.reason_codes, ("unverified_artifact",))
        self.assertNotEqual(fingerprint({"text": "extra"}), artifact.fingerprint)


class PackageTests(unittest.TestCase):
    def test_version_and_stdlib_imports(self):
        self.assertEqual(__version__, "0.1.0")
        for path in (ROOT / "src").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level or not node.module:
                        continue
                    names = [node.module.split(".")[0]]
                else:
                    continue
                for name in names:
                    self.assertTrue(
                        name in sys.stdlib_module_names or name == "orca_governor",
                        f"{path.name} imports {name}",
                    )


class HygieneTests(unittest.TestCase):
    def test_repository_has_no_personal_markers(self):
        banned = [
            "\u5927\u5b66" + "\u6210\u957f",
            "\u661f" + "\u56fe",
            "\u5143" + "\u620e",
            "\u63a8" + "\u514d",
            "\u4fdd" + "\u7814",
            "\u7efc" + "\u6d4b",
            "\u7b2c\u4e8c" + "\u8bfe\u5802",
            "\u5317\u4eac" + "\u4fe1\u606f",
            "\u901a\u4fe1" + "\u5de5\u7a0b",
            "growth" + "-os",
            "D:" + "\\codex",
            "D:" + "/codex",
        ]
        email = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
        skip = {".git", "__pycache__", ".venv", "venv"}
        for path in ROOT.rglob("*"):
            if not path.is_file() or any(part in skip for part in path.parts):
                continue
            text = path.read_text(encoding="utf-8")
            for marker in banned:
                self.assertNotIn(marker, text, str(path))
            found = email.search(text)
            self.assertIsNone(found, f"{path} contains an email-like token")


if __name__ == "__main__":
    unittest.main()
