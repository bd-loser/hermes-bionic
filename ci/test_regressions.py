"""Regression checks for bundle validation and the scheduled-build gate."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from pip._vendor.packaging.tags import Tag

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wheelhouse", ROOT / "check-wheelhouse.py")
wheelhouse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wheelhouse)


class WheelhouseTests(unittest.TestCase):
    def test_dotted_and_normalized_names(self):
        for filename in ("ruamel.yaml-0.18.16-py3-none-any.whl",
                         "ruamel_yaml-0.18.16-py3-none-any.whl"):
            self.assertEqual(wheelhouse.missing_wheels(
                "ruamel.yaml==0.18.16", [filename], {Tag("py3", "none", "any")}), [])

    def test_wrong_version_or_platform_is_missing(self):
        for filename in ("ruamel_yaml-0.18.15-py3-none-any.whl",
                         "ruamel_yaml-0.18.16-cp313-cp313-linux_x86_64.whl"):
            self.assertEqual(wheelhouse.missing_wheels(
                "ruamel.yaml==0.18.16", [filename], {Tag("py3", "none", "any")}),
                ["ruamel.yaml==0.18.16"])


class GateTests(unittest.TestCase):
    def test_history_gate(self):
        scenarios = [
            ([], False, 0, False),
            ([{"status": "completed", "conclusion": "success"}], False, 0, False),
            ([{"status": "completed", "conclusion": "failure"}], False, 0, True),
            ([{"status": "completed", "conclusion": "cancelled"}], False, 0, True),
            ([{"status": "completed", "conclusion": "timed_out"}], False, 0, True),
            ([{"status": "in_progress"}], True, 0, True),
            ([{"status": "queued"}], False, 0, True),
            ([{"status": "completed", "conclusion": "failure"}], True, 0, False),
            ([], True, 1, True),
        ]
        for runs, force, api_exit, expected in scenarios:
            with self.subTest(runs=runs, force=force, api_exit=api_exit), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                shim = path / "gh"
                shim.write_text('#!/bin/sh\nprintf "%s" "$RUNS"\nexit "$API_EXIT"\n')
                # Use this host's shell; Android has no /bin/sh.
                shim.write_text(shim.read_text().replace("/bin/sh", subprocess.check_output(
                    ["sh", "-c", "command -v sh"], text=True).strip(), 1))
                shim.chmod(0o755)
                output = path / "output"
                output.touch()
                env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                           RUNS=json.dumps(runs), API_EXIT=str(api_exit), OURS="test/repo",
                           FORCE=str(force).lower(), GITHUB_OUTPUT=str(output),
                           GITHUB_STEP_SUMMARY=str(path / "summary"))
                subprocess.run(["bash", str(ROOT / "watch-build-gate.sh")], env=env, check=True)
                self.assertEqual("paused=true" in output.read_text(), expected)


class ReadReqTests(unittest.TestCase):
    """The pin shapes that broke two consecutive builds, in one table.

    `psutil` and `primp` both failed the same way: the build script hardcoded
    or grepped for one shape of a pin that upstream had since changed. These
    cases are the shapes actually served, so a future refactor that
    re-introduces literal matching fails here instead of in CI.
    """

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("readreq", ROOT / "read-req.py")
        cls.readreq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.readreq)

    def req(self, deps, want="psutil", env=None):
        return self.readreq.applicable(
            {"dependencies": deps}, want,
            env or {"sys_platform": "android", "python_version": "3.14"})

    def test_bare_pin(self):
        self.assertEqual(str(self.req(["psutil==7.2.2"]).specifier), "==7.2.2")

    def test_marker_gated_pin_is_skipped_when_marker_fails(self):
        deps = ["psutil==7.2.2; sys_platform == 'linux'"]
        self.assertIsNone(self.req(deps))

    def test_marker_gated_pin_is_taken_when_marker_matches(self):
        deps = ["psutil==7.2.2; sys_platform == 'android' and python_version >= '3.14'"]
        self.assertEqual(str(self.req(deps).specifier), "==7.2.2")

    def test_git_source_pin(self):
        deps = ["psutil @ git+https://github.com/giampaolo/psutil.git@380bd2b"
                " ; sys_platform == 'android'"]
        self.assertEqual(self.req(deps).url,
                         "git+https://github.com/giampaolo/psutil.git@380bd2b")

    def test_gated_and_source_pins_side_by_side(self):
        # v0.21.6+ upstream shape: the two branches must never both match, and
        # android must land on the source pin.
        deps = [
            "psutil==7.2.2; sys_platform != 'android' and python_version >= '3.14'",
            "psutil @ git+https://github.com/giampaolo/psutil.git@abc123"
            " ; sys_platform == 'android' and python_version >= '3.14'",
        ]
        self.assertEqual(self.req(deps).url, "git+https://github.com/giampaolo/psutil.git@abc123")
        self.assertEqual(
            str(self.req(deps, env={"sys_platform": "linux", "python_version": "3.14"}).specifier),
            "==7.2.2")

    def test_extra_dependencies_are_searched(self):
        # browser-harness and primp live in extras, not core dependencies.
        project = {"dependencies": [], "optional-dependencies": {"web": ["ddgs==9.16.0"]}}
        req = self.readreq.applicable(
            project, "ddgs", {"sys_platform": "android", "python_version": "3.14"})
        self.assertEqual(str(req.specifier), "==9.16.0")

    def test_missing_requirement_is_none(self):
        self.assertIsNone(self.req(["psutil==7.2.2"], want="primp"))


if __name__ == "__main__":
    unittest.main()
