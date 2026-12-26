import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from tests.support import ROOT
from tildone.rules import RULES

NAME = "unapproved-outbound"
PUSH = "git push origin docs"
MUTATION = """gh api graphql -f query='mutation($id: ID!) { closeIssue(input: {issueId: $id}) { clientMutationId } }'"""

BLOCKED = {
    "push": "git push",
    "push a branch": PUSH,
    "a branch with a slash": "git push -u origin feature/docs",
    "force": "git push --force-with-lease origin docs",
    "delete": "git push origin --delete docs",
    "delete with a colon": "git push origin :docs",
    "options of git": "git -C app -c push.default=current --no-pager push",
    "git by its path": "/usr/bin/git push",
    "a url": "git push https://example.com/a/b.git main",
    "an ssh address": "git push git@example.com:a/b.git main",
    "an option before the remote": "git push -o ci.skip origin main",
    "an option value that looks like -n": "git push -onightly origin main",
    "an option value that looks like a path": "git push --push-option ./notes origin main",
    "a url in --repo": "git push --repo=https://example.com/a/b.git",
    "a remote after a path in --repo": "git push --repo ../copy.git origin",
    "after &&": "make && git push && echo pushed",
    "in a pipeline": "git push 2>&1 | tail -3",
    "in the background": "(git push; echo pushed) &",
    "in a loop": "for name in a b; do git push origin $name; done",
    "in a substitution": 'out="$(git push 2>&1)"',
    "in backquotes": "out=`git push 2>&1`",
    "with an assignment": "GIT_TRACE=1 git push",
    "with a time limit": "timeout 60 git push",
    "bash -c": "bash -c 'git push origin docs'",
    "bash -c with a time limit": "timeout 60 bash -c 'cd app && git push'",
    "nested shells": """timeout 60 sh -c "bash -lc 'git push'" """,
    "heredoc for a shell": "bash <<'EOF'\ncd app\ngit push\nEOF\n",
    "heredoc for a shell with a time limit": "timeout 60 bash <<'EOF'\ngit push\nEOF\n",
    "after a heredoc": "cat > note <<EOF\nit's text\nEOF\ngit push",
    "pull request": "gh pr create --title Docs --body-file body.md",
    "pull request, other name": "gh pr new --fill",
    "merge": "gh pr merge 5 --squash",
    "repository option first": "gh -R example/app pr comment 5 --body hi",
    "repository option inside": "gh issue --repo example/app close 5",
    "branch for an issue": "gh issue develop 5 --checkout",
    "release": "gh release upload v1 app.zip",
    "repository": "gh repo delete example/app --yes",
    "sync a repository on GitHub": "gh repo sync example/app",
    "deploy key": "gh repo deploy-key add key.pub",
    "workflow": "gh workflow run ci.yml",
    "workflow run": "gh run rerun 123",
    "gist": "gh gist create notes.md",
    "secret": "gh secret set TOKEN < token.txt",
    "variable": "gh variable delete MODE",
    "label": "gh label create bug",
    "cache": "gh cache delete --all",
    "api with a method": "gh api -X POST repos/example/app/issues",
    "api with an attached method": "gh api -XDELETE repos/example/app/issues/5/lock",
    "api with a long method": "gh api repos/example/app --method=patch",
    "api with a long method and a space": "gh api --method PUT repos/example/app/topics",
    "api with a field": "gh api repos/example/app/issues -f title=hi",
    "api with an attached field": "gh api repos/example/app/issues -Fnumber=5",
    "api with a long field": "gh api repos/example/app/issues --raw-field=title=hi",
    "api with a body": "gh api repos/example/app/issues --input issue.json",
    "api with a mutation": MUTATION,
    "api whose field is about markdown": "gh api repos/example/app/issues -f title=markdown",
}

ALLOWED = {
    "dry run": "git push --dry-run origin docs",
    "short dry run": "git push -n",
    "short dry run with another option": "git push -un origin docs",
    "a relative path": "git push ../copy.git main",
    "an absolute path": "git push -q /tmp/copy.git main",
    "a path in a variable": 'git push "$dir/copy.git" main',
    "a path with a colon": "git push ./a:b main",
    "a file address": "git push file:///tmp/copy.git main",
    "a path in --repo": "git push --repo=../copy.git",
    "this repository": "git push . main:docs",
    "help": "git push --help",
    "stash": "git stash push -m wip",
    "a branch called push": "git switch push",
    "another git command": "git -C push fetch origin",
    "double quotes": 'git commit -m "docs: explain git push"',
    "single quotes": "grep -rn 'gh pr create' docs",
    "echo": "echo git push",
    "a comment": "make # git push\n# git push\necho ok",
    "heredoc for a file": "cat > release.sh <<'EOF'\ngit push\nEOF\n",
    "text for another program": "ssh example.com 'git push'",
    "a script": "bash release.sh push",
    "read a pull request": "gh pr view 5 --comments",
    "read with a repository option": "gh -R example/app pr list",
    "check out a pull request": "gh pr checkout 5",
    "dry run of a pull request": "gh pr create --fill --dry-run",
    "help of gh": "gh pr merge --help",
    "branches of an issue": "gh issue develop --list 5",
    "sync this repository": "gh repo sync --branch main",
    "deploy keys": "gh repo deploy-key list",
    "download": "gh release download v1",
    "watch": "gh run watch 123",
    "search for a word": "gh search issues pr merge",
    "api": "gh api repos/example/app/issues --jq '.[].title'",
    "api with fields that are read": "gh api -X GET search/issues -f q=bug",
    "api with fields that are read, attached": "gh api --method=get search/issues -fq=bug",
    "api that renders text": "gh api markdown -f text=hi",
    "api that renders text, options first": "gh api -H 'X-A: b' -f text=hi /markdown",
    "api with a query": "gh api graphql -f query='{ viewer { login } }'",
    "gh alone": "gh",
    "unclosed quote": "git push; echo 'oops",
    "unreadable inner text": """bash -c "git push; echo 'oops" """,
    "empty": "",
}


class OutboundTest(unittest.TestCase):
    def check(self, command, *args):
        self.assertIn(NAME, RULES)
        return RULES[NAME](command, *args)

    def test_an_outbound_command_is_blocked(self):
        for name, command in BLOCKED.items():
            with self.subTest(name):
                self.assertIsNotNone(self.check(command))

    def test_everything_else_is_allowed(self):
        for name, command in ALLOWED.items():
            with self.subTest(name):
                self.assertIsNone(self.check(command))

    def test_the_message_names_the_command_and_what_to_do(self):
        message = self.check(f"make && GIT_TRACE=1 {PUSH} 2>&1 | tail -3")
        self.assertIn(f"\n    GIT_TRACE=1 {PUSH} 2>&1\n", message)
        self.assertNotIn("make", message)
        self.assertIn("another form", message)
        self.assertIn("commit", message)
        self.assertNotIn("approved only", message)

    def test_the_message_names_the_approved_commands(self):
        message = self.check("git push --force origin docs", None, [PUSH, "gh pr create --fill"])
        self.assertIn(f"\n    {PUSH}\n    gh pr create --fill\n", message)
        self.assertIn("alone", message)

    def test_the_message_names_every_blocked_command(self):
        message = self.check("git push origin a\nmake\nbash -c 'gh pr create --fill'")
        self.assertIn("\n    git push origin a; gh pr create --fill\n", message)

    def test_a_message_of_ones_own(self):
        message = self.check(PUSH, "No: {command} {approved}", [PUSH])
        self.assertEqual(message, f"No: {PUSH} {{approved}}")

    def test_a_long_command_is_shortened(self):
        self.assertLess(len(self.check(f"gh pr create --body '{'x' * 5000}'")), 1000)


class ApprovalTest(unittest.TestCase):
    """The hook compares the whole call with each approval."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name) / "repo"
        (self.root / "sub").mkdir(parents=True)
        self.blocked = pathlib.Path(temp.name) / "blocked"

    def denied(self, command, cwd=None, approved=(PUSH,), checks=()):
        given = {
            "messages": {NAME: None}, "approved": approved, "checks": checks,
            "root": str(self.root), "blocked": str(self.blocked),
        }
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or self.root)}
        result = subprocess.run(
            [sys.executable, "-I", str(ROOT / "tildone/hook.py"), json.dumps(given)],
            input=json.dumps(payload), capture_output=True, text=True, timeout=20,
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return '"permissionDecision": "deny"' in result.stdout

    def recorded(self):
        return [json.loads(line) for line in self.blocked.read_text().splitlines()] if self.blocked.exists() else []

    def test_the_approved_command_alone_is_allowed(self):
        for command in (PUSH, f"  {PUSH}\n"):
            with self.subTest(command):
                self.assertFalse(self.denied(command))
        self.assertEqual(self.recorded(), [])

    def test_anything_else_is_blocked(self):
        for command in (
            f"{PUSH} && git push origin main", f"cd ../other && {PUSH}", f"{PUSH} 2>&1 | tail", f"{PUSH} main",
            "git push --force origin docs", "git push  origin docs", f"{PUSH}\ngit push origin main",
            f"bash -c '{PUSH}'", "git push origin",
        ):
            with self.subTest(command):
                self.assertTrue(self.denied(command))

    def test_it_must_start_in_the_root(self):
        self.assertTrue(self.denied(PUSH, cwd=self.root / "sub"))
        self.assertTrue(self.denied(PUSH, cwd=self.root.parent))
        link = self.root.parent / "link"
        link.symlink_to(self.root)
        self.assertFalse(self.denied(PUSH, cwd=link))

    def test_without_an_approval_it_is_blocked(self):
        self.assertTrue(self.denied(PUSH, approved=()))

    def test_a_check_counts_as_approved_in_the_same_way(self):
        check = "git push --porcelain origin docs | grep -q '*'"
        self.assertFalse(self.denied(check, checks=(check,)))
        self.assertTrue(self.denied(f"{check}; git push", checks=(check,)))
        self.assertTrue(self.denied(check, checks=(check,), cwd=self.root / "sub"))

    def test_blocked_commands_are_recorded(self):
        self.denied("make && git push origin a && gh pr create --fill | cat")
        self.denied("make")
        self.denied("gh api repos/example/app/issues --input - <<'EOF'\n{\"title\": \"hi\"}\nEOF\n")
        self.assertEqual(self.recorded(), [
            "git push origin a", "gh pr create --fill",
            "gh api repos/example/app/issues --input - <<'EOF'\n{\"title\": \"hi\"}",
        ])


if __name__ == "__main__":
    unittest.main()
