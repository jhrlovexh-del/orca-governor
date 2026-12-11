"""Contract tests for the four Orca skill files."""

from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = {
    "budgeted-router": ("max_fan_out", "fan_out_cap", "not_relevant"),
    "evidence-gate": ("VERIFIED", "UNVERIFIED", "STALE", "REJECTED", "abstract"),
    "assurance-arbiter": ("PASS", "WARNING", "BLOCK", "base_state_version"),
    "brief-synth": ("fingerprint", "state_version", "max_chars"),
}
SECTIONS = (
    "Purpose",
    "When to use",
    "Input contract",
    "Output contract",
    "Rules",
    "Boundaries",
    "Examples",
)


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        raise AssertionError("skill is missing frontmatter")
    end = text.index("\n---\n", 3)
    fields = {}
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return fields


class SkillContractTests(unittest.TestCase):
    def test_four_skills_have_frontmatter_and_sections(self):
        for name, tokens in SKILLS.items():
            path = ROOT / "skills" / name / "SKILL.md"
            self.assertTrue(path.is_file(), str(path))
            text = path.read_text(encoding="utf-8")
            fields = frontmatter(text)
            self.assertEqual(fields["name"], name)
            self.assertTrue(fields["description"])
            for section in SECTIONS:
                self.assertIn(f"## {section}", text)
            self.assertIn("```json", text)
            for token in tokens:
                self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()
