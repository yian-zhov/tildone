"""A bare repository and a scripted `gh` that stand in for GitHub, for the tests that run `tdn --pr`."""
import json
import sys

from tests.support import CHECK, WORK, RunTestCase

ADDRESS = "https://github.com/example/project.git"
CARD_BRANCH = "tdn/add-out"

# Stands in for `gh`. It takes only the flags that tdn needs, and keeps the pull requests in the file `pulls`.
# The file `gh-plan` can name a subcommand and what goes wrong in it.
FAKE_GH = """#!{python}
import argparse, json, os, pathlib, signal, subprocess, sys
state = pathlib.Path(os.environ["FAKE_STATE"])
if os.environ.get("GH_PROMPT_DISABLED") != "1":
    sys.exit("fake gh: tdn must turn off the prompts")
parser = argparse.ArgumentParser(allow_abbrev=False)
kinds = parser.add_subparsers(dest="kind", required=True)
verbs = kinds.add_parser("pr").add_subparsers(dest="verb", required=True)
create, listing, view = (verbs.add_parser(name, allow_abbrev=False) for name in ("create", "list", "view"))
for flag in ("-R", "-B", "-H", "-t", "-F"):
    create.add_argument(flag, required=True)
for flag in ("-R", "-H", "-s", "--json"):
    listing.add_argument(flag, required=True)
view.add_argument("url")
view.add_argument("--json", required=True)
args = parser.parse_args()
if args.verb != "view" and args.R != "github.com/example/project":
    sys.exit("fake gh: no repository " + args.R)
plan = json.loads((state / "gh-plan").read_text()) if (state / "gh-plan").exists() else {{}}
trouble = plan.get(args.verb)
if trouble == "refuse":
    sys.exit("fake gh: refused")
if trouble == "die-before":
    os.kill(os.getppid(), signal.SIGKILL)
    sys.exit(1)
if trouble == "interrupt":
    os.kill(os.getppid(), signal.SIGINT)
    signal.pause()
pulls = json.loads((state / "pulls").read_text())
def tip(branch):
    command = ["git", "--git-dir", str(state / "remote.git"), "rev-parse", "--verify", "-q", "refs/heads/" + branch]
    return subprocess.run(command, stdout=subprocess.PIPE, text=True).stdout.strip()
def shown(pull):
    if pull["state"] == "OPEN" and not pull["isCrossRepository"]:
        pull = {{**pull, "headRefOid": tip(pull["headRefName"]) or pull["headRefOid"]}}
    return {{name: pull[name] for name in args.json.split(",")}}
if args.verb == "view":
    print(json.dumps(next(shown(pull) for pull in pulls if pull["url"] == args.url)))
elif args.verb == "list":
    if args.s != "all":
        sys.exit("fake gh: only the open pull requests were asked for")
    print(json.dumps([shown(pull) for pull in reversed(pulls) if pull["headRefName"] == args.H]))
else:
    same = [pull for pull in pulls if pull["headRefName"] == args.H and not pull["isCrossRepository"]]
    if not tip(args.H) or not tip(args.B) or any(pull["state"] == "OPEN" for pull in same):
        sys.exit("fake gh: a branch is missing, or a pull request already exists")
    if args.F != "-" or not args.t or len(args.t) > 256:
        sys.exit("fake gh: bad title or text")
    number = len(pulls) + 1
    url = "https://github.com/example/project/pull/" + str(number)
    pulls.append({{
        "number": number, "url": url, "state": "OPEN", "headRefName": args.H, "headRefOid": tip(args.H),
        "baseRefName": args.B, "isCrossRepository": False, "mergeCommit": None,
        "title": args.t, "body": sys.stdin.read(),
    }})
    (state / "pulls").write_text(json.dumps(pulls))
    if trouble == "die-after":
        os.kill(os.getppid(), signal.SIGKILL)
    if trouble == "fail-after":
        sys.exit("fake gh: the connection was lost")
    print(url)
"""


class PullRequestTestCase(RunTestCase):
    """The repository of RunTestCase, with main at the same commit as main on the remote `origin`."""

    def setUp(self):
        super().setUp()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH.format(python=sys.executable))
        gh.chmod(0o755)
        self.remote = self.temp / "remote.git"
        self.git("clone", "-q", "--bare", str(self.repo), str(self.remote))
        self.git("config", f"url.{self.remote}.insteadOf", ADDRESS)
        self.git("remote", "add", "origin", ADDRESS)
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", "--set-upstream-to", "origin/main", "main")
        self.save_pulls([])

    def on_remote(self, *args):
        return self.git("--git-dir", str(self.remote), *args)

    def remote_refs(self):
        lines = self.on_remote("for-each-ref", "--format=%(refname:lstrip=2) %(objectname)").splitlines()
        return dict(line.split() for line in lines)

    def commit_on_remote(self, branch, start="main", tree=None, message="feat: theirs"):
        """Add a commit to a branch there, as somebody else would."""
        commit = self.on_remote(
            "-c", "user.name=Other", "-c", "user.email=other@example.com",
            "commit-tree", tree or f"{start}^{{tree}}", "-p", start, "-m", message,
        )
        self.on_remote("update-ref", f"refs/heads/{branch}", commit)
        return commit

    def delete_on_remote(self, branch):
        self.on_remote("update-ref", "-d", f"refs/heads/{branch}")

    def share_main(self):
        """Bring main on the remote to the local main."""
        self.on_remote("fetch", "-q", str(self.repo), "main:main")
        self.git("fetch", "-q", "origin")
        self.base = self.git("rev-parse", "main")

    def pulls(self):
        return json.loads((self.temp / "pulls").read_text())

    def save_pulls(self, pulls):
        (self.temp / "pulls").write_text(json.dumps(pulls))

    def change_pull(self, **fields):
        *others, last = self.pulls()
        self.save_pulls([*others, {**last, **fields}])

    def squash_merge(self):
        """Merge the last pull request the way that leaves none of its commits on main."""
        pull = self.pulls()[-1]
        commit = self.commit_on_remote("main", tree=f"{pull['headRefOid']}^{{tree}}", message=pull["title"])
        self.change_pull(state="MERGED", mergeCommit={"oid": commit})

    def plan(self, **trouble):
        (self.temp / "gh-plan").write_text(json.dumps(trouble))

    def make_private(self):
        self.write(".git/info/exclude", ".tildone/\n")

    def deliver(self, *args, steps=(WORK,)):
        return self.tdn("Add out", "--check", CHECK, "--pr", *args, steps=steps)

    def killed(self, **trouble):
        """Deliver, and let gh kill tdn on the way."""
        self.plan(**trouble)
        result = self.deliver()
        self.assertEqual(result.returncode, -9, result.stdout + result.stderr)
        self.plan()

    def refuse_push(self):
        """Install a hook that refuses the finished work, but not the dry run before it."""
        return self.hook(
            "pre-push", "git log -1 --format=%s | grep -q 'chore: start$' && exit 0\necho no secrets\nexit 1"
        )

    def assert_delivered(self, result, count=1):
        """The last pull request holds the work, and nothing is left here."""
        self.assert_exit(result, 0)
        self.assertEqual(len(self.pulls()), count)
        pull = self.pulls()[-1]
        self.assertIn(pull["url"], result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("branch", "--list", "tdn/*"), "")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.states(), [])
        return pull

    def assert_waiting(self, result, *messages):
        """The work is verified and closed on its branch, but tdn could not finish the delivery."""
        self.assert_exit(result, 1)
        for message in (*messages, "tdn resume add-out"):
            self.assertIn(message, result.stderr)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("log", "-1", "--format=%s", CARD_BRANCH), "chore: close task add-out")
        self.assertIn("status: done\n", self.git("show", f"{CARD_BRANCH}:.tildone/tasks/add-out.md"))
        self.assertEqual(self.states(), ["add-out.json"])
