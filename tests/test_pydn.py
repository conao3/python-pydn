import csv
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from pydn import __main__ as pydn

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "src"


def fake_setup_step(command, description):
    """Create only the files that mark a virtual environment as usable."""
    venv = pathlib.Path(command[-1])
    (venv / "pyvenv.cfg").touch()
    python = pydn.venv_python(venv)
    python.parent.mkdir()
    python.touch()


class DependencyTests(unittest.TestCase):
    def test_parse_only_top_level_comments_and_preserve_colons(self):
        with tempfile.TemporaryDirectory() as directory:
            script = pathlib.Path(directory) / "script.py"
            script.write_bytes(
                b"#!/usr/bin/env python\n"
                b"# coding: latin-1\n"
                b"# commentaire fran\xe7ais\n"
                b"x = '''\n"
                b"# pydn: inside-a-string\n"
                b"'''  # pydn: inline\n"
                b"if True:\n"
                b"    # pydn: indented\n"
                b"    pass\n"
                b"# pydn:   library @ https://example.invalid:1234/wheel.whl#sha256=abc  \n"
                b"# pydn: another-library>=2 ; python_version < '3.15'\n"
            )
            self.assertEqual(
                pydn.read_dependencies(script),
                [
                    "library @ https://example.invalid:1234/wheel.whl#sha256=abc",
                    "another-library>=2 ; python_version < '3.15'",
                ],
            )

    def test_invalid_declarations_report_line_number(self):
        for argument in ("", "--upgrade", "-r requirements.txt"):
            with self.subTest(argument=argument), tempfile.TemporaryDirectory() as directory:
                script = pathlib.Path(directory) / "script.py"
                script.write_text(f"# comment\n# pydn: {argument}\n", encoding="utf-8")
                with self.assertRaisesRegex(pydn.PydnError, ":2: expected a dependency"):
                    pydn.read_dependencies(script)

    def test_cache_key_changes_with_script_dependencies_or_interpreter(self):
        path = pathlib.Path("test.py")
        key = pydn.environment_key(path, ["library==1"])
        self.assertNotEqual(pydn.environment_key(path, ["library==2"]), key)
        self.assertNotEqual(pydn.environment_key(path, []), key)
        self.assertNotEqual(pydn.environment_key(pathlib.Path("other.py"), ["library==1"]), key)
        with patch.object(sys, "version", "another Python version"):
            self.assertNotEqual(pydn.environment_key(path, ["library==1"]), key)

    def test_reject_invalid_cache_pointer(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = pathlib.Path(directory)
            pointer = cache / "ready"
            for content in (b"../outside\n", b"/absolute\n", b"env-missing\n", b"\xff\n"):
                with self.subTest(content=content):
                    pointer.write_bytes(content)
                    self.assertIsNone(pydn.cached_python(cache))

    def test_venv_creation_failure_leaves_no_cache_hit(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(pydn, "setup_step", side_effect=pydn.PydnError("venv failed")),
        ):
            cache = pathlib.Path(directory)
            with self.assertRaisesRegex(pydn.PydnError, "venv failed"):
                pydn.prepare_environment(cache, [], offline=True)
            self.assertIsNone(pydn.cached_python(cache))
            self.assertEqual(list(cache.iterdir()), [])

    def test_failed_publication_removes_environment_and_keeps_pointer(self):
        for error in (PermissionError, KeyboardInterrupt):
            with (
                self.subTest(error=error),
                tempfile.TemporaryDirectory() as directory,
                patch.object(pydn, "setup_step", side_effect=fake_setup_step),
                patch.object(pathlib.Path, "replace", side_effect=error),
            ):
                cache = pathlib.Path(directory)
                pointer = cache / "ready"
                pointer.write_bytes(b"env-missing\n")
                with self.assertRaises(error):
                    pydn.prepare_environment(cache, [], offline=True)
                self.assertEqual(list(cache.iterdir()), [pointer])
                self.assertEqual(pointer.read_bytes(), b"env-missing\n")

    def test_interrupt_after_publication_keeps_environment(self):
        replace = pathlib.Path.replace

        def interrupted_replace(source, target):
            replace(source, target)
            raise KeyboardInterrupt

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(pydn, "setup_step", side_effect=fake_setup_step),
            patch.object(pathlib.Path, "replace", interrupted_replace),
        ):
            cache = pathlib.Path(directory)
            with self.assertRaises(KeyboardInterrupt):
                pydn.prepare_environment(cache, [], offline=True)
            self.assertIsNotNone(pydn.cached_python(cache))

    def test_unknown_home_directory_is_reported_without_traceback(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(pathlib.Path, "home", side_effect=RuntimeError("no home directory")),
            patch.object(sys, "stderr", new_callable=io.StringIO) as stderr,
        ):
            script = pathlib.Path(directory) / "script.py"
            script.write_text("", encoding="utf-8")
            self.assertEqual(pydn.main([str(script)]), 1)
            self.assertEqual(stderr.getvalue(), "pydn: no home directory\n")

    def test_parse_args_forwards_everything_after_script(self):
        for argv, offline, file, script_args in (
            (["s.py", "--", "a"], False, "s.py", ["--", "a"]),
            (["s.py", "--"], False, "s.py", ["--"]),
            (["s.py", "--", "--", "a"], False, "s.py", ["--", "--", "a"]),
            (["s.py", "a", "--", "--offline"], False, "s.py", ["a", "--", "--offline"]),
            (["s.py", "--offline"], False, "s.py", ["--offline"]),
            (["--offline", "s.py", "--", "a"], True, "s.py", ["--", "a"]),
            (["--offline", "--", "-s.py", "--", "a"], True, "-s.py", ["--", "a"]),
            (["-", "--", "a"], False, "-", ["--", "a"]),
        ):
            with self.subTest(argv=argv):
                args = pydn.parse_args(argv)
                self.assertEqual(
                    (args.offline, args.file, args.script_args), (offline, file, script_args)
                )

    def test_signal_exit_status(self):
        self.assertEqual(pydn.exit_status(-15), 143)


def write_fixture_wheel(wheel_dir, version):
    """Build a tiny, universal wheel without contacting the package index."""
    dist = f"pydn_fixture-{version}.dist-info"
    files = {
        "pydn_fixture.py": f"VERSION = {version!r}\n",
        f"{dist}/METADATA": f"Metadata-Version: 2.1\nName: pydn-fixture\nVersion: {version}\n",
        f"{dist}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = io.StringIO(newline="")
    csv.writer(record).writerows((name, "", "") for name in [*files, f"{dist}/RECORD"])
    files[f"{dist}/RECORD"] = record.getvalue()
    with zipfile.ZipFile(wheel_dir / f"pydn_fixture-{version}-py3-none-any.whl", "w") as wheel:
        for name, content in files.items():
            wheel.writestr(name, content)


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.wheels = self.root / "wheels"
        self.wheels.mkdir()
        tmp = self.root / "tmp"
        tmp.mkdir()
        self.cache = self.home / ".cache" / "pydn" / "venv"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
        self.env.update(
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            PYTHONPATH=str(SOURCE_DIR),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONNOUSERSITE="1",
            PIP_CONFIG_FILE=os.devnull,
            PIP_NO_CACHE_DIR="1",
            PIP_NO_INDEX="1",
            PIP_FIND_LINKS=str(self.wheels),
            TEMP=str(tmp),
            TMP=str(tmp),
            TMPDIR=str(tmp),
        )

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "pydn", *args],
            cwd=self.root,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def write_script(self, name, content):
        (self.root / name).write_text(content, encoding="utf-8")

    def assert_succeeded(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_script_argument_forwarding_and_exit_status(self):
        self.write_script(
            "my script.py", "import json, sys\nprint(json.dumps(sys.argv))\nsys.exit(23)\n"
        )
        result = self.run_cli("--offline", "my script.py", "--help", "two words", "--offline")
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(
            json.loads(result.stdout), ["my script.py", "--help", "two words", "--offline"]
        )
        self.assertIn("creating virtual environment", result.stderr)
        self.assertNotIn("installing dependencies", result.stderr)
        cached = self.run_cli("my script.py")
        self.assertEqual(cached.returncode, 23, cached.stderr)
        self.assertEqual(cached.stderr, "")

    def test_dash_prefixed_script_name(self):
        self.write_script("-script.py", "print('dash script')\n")
        result = self.run_cli("--", "-script.py")
        self.assert_succeeded(result)
        self.assertEqual(result.stdout.strip(), "dash script")

    def test_invalid_or_missing_script_does_not_create_cache(self):
        for script in ("missing.py", "invalid.py"):
            with self.subTest(script=script):
                self.write_script("invalid.py", "# pydn: --target somewhere\nprint('do not run')\n")
                result = self.run_cli(script)
                self.assertEqual(result.returncode, 1)
                self.assertIn(script, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.cache.exists())

    def test_dependency_versions_removal_and_return_to_old_cache(self):
        for version in ("1.0", "2.0"):
            write_fixture_wheel(self.wheels, version)

        def use_version(version):
            self.write_script(
                "script.py",
                f"# pydn: pydn-fixture=={version}\nimport pydn_fixture\n"
                "print(pydn_fixture.VERSION)\n",
            )

        for version in ("1.0", "2.0"):
            use_version(version)
            result = self.run_cli("script.py")
            self.assert_succeeded(result)
            self.assertEqual(result.stdout.strip(), version)
            self.assertIn("installing dependencies", result.stderr)

        use_version("1.0")
        earlier = self.run_cli("--offline", "script.py")
        self.assert_succeeded(earlier)
        self.assertEqual(earlier.stdout.strip(), "1.0")
        self.assertEqual(earlier.stderr, "")

        self.write_script(
            "script.py",
            "from importlib.util import find_spec\nprint(find_spec('pydn_fixture') is None)\n",
        )
        removed = self.run_cli("--offline", "script.py")
        self.assert_succeeded(removed)
        self.assertEqual(removed.stdout.strip(), "True")

    def test_offline_cache_miss_and_install_retry(self):
        self.write_script(
            "script.py",
            "# pydn: pydn-fixture==1.0\nimport pydn_fixture\nprint('ran the script')\n",
        )
        missing = self.run_cli("--offline", "script.py")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("dependencies are not cached", missing.stderr)
        self.assertEqual(missing.stdout, "")
        self.assertFalse(self.cache.exists())

        failed = self.run_cli("script.py")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("installing dependencies failed", failed.stderr)
        self.assertEqual(failed.stdout, "")
        self.assertEqual(list(self.cache.glob("*/ready")), [])
        self.assertEqual(list(self.cache.glob("*/env-*")), [])

        write_fixture_wheel(self.wheels, "1.0")
        retry = self.run_cli("script.py")
        self.assert_succeeded(retry)
        self.assertEqual(retry.stdout.strip(), "ran the script")
        self.assertEqual(len(list(self.cache.glob("*/ready"))), 1)


if __name__ == "__main__":
    unittest.main()
