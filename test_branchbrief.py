from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import branchbrief


CLI = Path(__file__).with_name('branchbrief.py')


class BranchBriefTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "бележки [draft]"
        self.repo.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        self.git("init", "-q", "--initial-branch=main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit("First internal subject")
        self.git("tag", "-a", "v0.1", "-m", "annotated tag")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], env=self.env,
                                       stderr=subprocess.PIPE, text=True, timeout=7).strip()

    def commit(self, msg, body=None):
        self.git("commit", "-q", "--allow-empty", "-m", msg, *([] if body is None else ["-m", body]))
        return self.git("rev-parse", "HEAD")

    def cli(self, *args):
        return subprocess.run([sys.executable, str(CLI), "--repo", str(self.repo), *args],
                              env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=7)

    def test_grouped_tag_to_head_excludes_base_includes_head(self):
        feat = self.commit("feat(cli): добавя команда")
        fix = self.commit("fix: Handle spaces", "should not appear; long context")
        breaking = self.commit("feat(parser)!: Replace flag")
        r = self.cli("--from", "v0.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"Range: \x60{self.base[:12]}..{breaking[:12]}\x60", r.stdout)
        self.assertIn(f"## Features\n\n- cli: добавя команда (\x60{feat[:12]}\x60)", r.stdout)
        self.assertIn(f"## Fixes\n\n- Handle spaces (\x60{fix[:12]}\x60)", r.stdout)
        self.assertIn("## Breaking changes\n\n- parser: Replace flag", r.stdout)
        self.assertNotIn("First internal", r.stdout)
        self.assertNotIn("long context", r.stdout)

    def test_plain_preserves_raw_subject_and_explicit_target(self):
        feature = self.commit("feat(cli): First feature")
        self.commit("fix: After target")
        r = self.cli("--from", "v0.1", "--to", feature, "--plain")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## Changes\n\n- feat\\(cli\\): First feature", r.stdout)
        self.assertNotIn("After target", r.stdout)

    def test_merge_policy_including_merged_work(self):
        self.git("checkout", "-qb", "feature")
        self.commit("feat: From branch")
        self.git("checkout", "-q", "main")
        self.commit("fix: On main")
        self.git("merge", "-q", "--no-ff", "feature", "-m", "Merge feature branches")
        default = self.cli("--from", "v0.1")
        included = self.cli("--from", "v0.1", "--include-merges")
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertEqual(included.returncode, 0, included.stderr)
        self.assertIn("Commit entries: 2.", default.stdout)
        self.assertIn("From branch", default.stdout)
        self.assertNotIn("Merge feature branches", default.stdout)
        self.assertIn("Commit entries: 3.", included.stdout)
        self.assertIn("## Merge commits\n\n- Merge feature branches", included.stdout)

    def test_repo_selection_ignores_hook_environment(self):
        self.commit("feat: From the selected checkout")
        self.env["GIT_DIR"] = str(Path(self.temp.name) / "not-the-selected-repo")
        self.env["GIT_WORK_TREE"] = self.env["GIT_DIR"]
        r = self.cli("--from", "v0.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("From the selected checkout", r.stdout)

    def test_same_commit_yields_empty_draft(self):
        r = self.cli("--from", "v0.1", "--to", "HEAD")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No matching commits in this range.", r.stdout)

    def test_rejects_reversed_invalid_and_flag_like_refs(self):
        self.commit("feat: More work")
        for args in (("--from", "HEAD", "--to", "v0.1"), ("--from", "missing-name"), ("--from=--all",)):
            with self.subTest(args=args):
                r = self.cli(*args)
                self.assertEqual(r.returncode, 1)
                self.assertEqual(r.stdout, "")

    def test_commit_subject_is_markdown_literal_and_controls_are_removed(self):
        self.commit('docs: [link](https://example.invalid) <tag> **bold**\x1b[31m\u202E')
        self.commit("security: Preserve unfamiliar conventional type")
        self.commit("- nested-looking subject")
        self.commit("1. ordered-looking subject")
        r = self.cli("--from", "v0.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(r'\[link\]\(https://example.invalid\) &lt;tag&gt; \*\*bold\*\*', r.stdout)
        self.assertNotIn("\x1b", r.stdout)
        self.assertNotIn("\u202E", r.stdout)
        self.assertIn("security: Preserve unfamiliar", r.stdout)
        self.assertIn(r"- \- nested-looking", r.stdout)
        self.assertIn(r"- 1\. ordered-looking", r.stdout)

    def test_commit_bound_fails_instead_of_truncating(self):
        self.commit("feat: First")
        self.commit("feat: Second")
        with patch.object(branchbrief, "MAX_COMMITS", 1):
            with self.assertRaisesRegex(branchbrief.BriefError, "exceeds 1 commits"):
                branchbrief.read_range(self.repo, "v0.1", "HEAD")


if __name__ == "__main__":
    unittest.main()
