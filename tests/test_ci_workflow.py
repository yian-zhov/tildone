import pathlib
import re
import subprocess
import unittest

WORKFLOW = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
RESULT = "${{ needs.test.result }}"


def under(lines, key):
    """The lines of the block below `key:`, without the block's indentation and blank lines."""
    block = []
    for line in lines[lines.index(f"{key}:") + 1:] if f"{key}:" in lines else []:
        if line.strip() and not line.startswith(" "):
            break
        if line.strip():
            block.append(line)
    indent = min((len(line) - len(line.lstrip()) for line in block), default=0)
    return [line[indent:] for line in block]


def commands(job):
    return [line[len("- run: "):] for line in under(job, "steps") if line.startswith("- run: ")]


class CiWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        lines = self.text.splitlines()
        self.on = under(lines, "on")
        jobs = under(lines, "jobs")
        self.jobs = {line[:-1]: under(jobs, line[:-1]) for line in jobs if re.fullmatch(r"[\w-]+:", line)}
        self.result = self.jobs.get("ci-result", [])

    def test_every_push_to_the_trunk_or_a_landing_ref_starts_it(self):
        self.assertEqual(under(self.on, "push"), ['branches: [main, "land/**"]'])
        self.assertIn("pull_request:", self.on)
        self.assertEqual(under(self.on, "pull_request"), [])

    def test_every_check_runs_on_both_pythons_with_the_whole_history(self):
        job = self.jobs["test"]
        self.assertIn('python: ["3.9", "3.14"]', [line.strip() for line in job])
        self.assertIn("fetch-depth: 0", [line.strip() for line in job])
        self.assertEqual(commands(job), [
            "python3 -m unittest discover -s tests",
            "python3 tools/check_english.py files",
            "python3 tools/check_english.py log HEAD",
        ])
        self.assertNotIn("continue-on-error", self.text)

    def test_no_job_of_this_public_repository_runs_on_a_self_hosted_runner(self):
        for name, job in self.jobs.items():
            with self.subTest(name):
                self.assertIn("runs-on: ubuntu-24.04", job)

    def test_ci_result_always_runs_after_every_other_job(self):
        others = ", ".join(name for name in self.jobs if name != "ci-result")
        self.assertIn(f"needs: [{others}]", self.result)
        self.assertIn("if: ${{ always() }}", self.result)

    def test_ci_result_is_green_only_when_the_test_job_succeeded(self):
        self.assertEqual([RESULT in command for command in commands(self.result)], [True])
        command = commands(self.result)[0]
        for result, code in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)):
            with self.subTest(result):
                run = subprocess.run(["bash", "-e", "-c", command.replace(RESULT, result)])
                self.assertEqual(run.returncode, code)


if __name__ == "__main__":
    unittest.main()
