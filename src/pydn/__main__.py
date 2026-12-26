"""Run one Python script in an isolated, cached environment."""

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize


class PydnError(Exception):
    """An error that can be shown to a caller without a traceback."""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="reuse cached dependencies without running pip",
    )
    parser.add_argument("file", help="file to execute")
    parser.add_argument("script_args", nargs=argparse.REMAINDER, help="arguments for the script")
    argv = list(sys.argv[1:] if argv is None else argv)
    # argparse drops a "--" that directly follows the script name unless an
    # earlier "--" already ended pydn's own options.
    for index, argument in enumerate(argv):
        if argument == "--":
            break
        if argument == "-" or not argument.startswith("-"):
            argv.insert(index, "--")
            break
    return parser.parse_args(argv)


def read_dependencies(filepath: pathlib.Path) -> list[str]:
    prefix = "# pydn:"
    requirements = []
    # Follow Python's encoding rules and ignore apparent directives inside strings.
    with tokenize.open(filepath) as source:
        for token in tokenize.generate_tokens(source.readline):
            if (
                token.type != tokenize.COMMENT
                or token.start[1] != 0
                or not token.string.startswith(prefix)
            ):
                continue
            requirement = token.string[len(prefix) :].strip()
            if not requirement or requirement.startswith("-"):
                line, _ = token.start
                raise PydnError(
                    f"{filepath}:{line}: expected a dependency after {prefix} (not a pip option)"
                )
            requirements.append(requirement)
    return requirements


def environment_key(filepath: pathlib.Path, requirements: list[str]) -> str:
    # Include the interpreter so another Python version never reuses these packages.
    identity = [str(filepath), sys.executable, sys.version, sys.platform, requirements]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def venv_python(venv: pathlib.Path) -> pathlib.Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def cached_python(cache_dir: pathlib.Path) -> pathlib.Path | None:
    try:
        name = (cache_dir / "ready").read_text(encoding="ascii").strip()
    except (FileNotFoundError, UnicodeError):
        return None
    if not re.fullmatch(r"env-[a-z0-9_]+", name):
        return None
    venv = cache_dir / name
    python = venv_python(venv)
    if (venv / "pyvenv.cfg").is_file() and python.is_file():
        return python
    return None


def setup_step(command: list[str], description: str) -> None:
    status = subprocess.run(command, check=False, stdout=sys.stderr).returncode
    if status:
        raise PydnError(f"{description} failed (exit status {exit_status(status)})")


def prepare_environment(
    cache_dir: pathlib.Path, requirements: list[str], *, offline: bool
) -> pathlib.Path:
    if python := cached_python(cache_dir):
        return python
    if offline and requirements:
        raise PydnError("dependencies are not cached for this script; run again without --offline")

    cache_dir.mkdir(parents=True, exist_ok=True)
    # A venv must stay at the path where it was created: installed entry-point
    # scripts embed that path. Build at a unique path and publish a pointer only
    # after success, so concurrent runs can never pick up a partial install.
    venv = pathlib.Path(tempfile.mkdtemp(prefix="env-", dir=cache_dir))
    complete = False
    try:
        python = venv_python(venv)
        print("pydn: creating virtual environment...", file=sys.stderr)
        setup_step([sys.executable, "-m", "venv", str(venv)], "creating virtual environment")

        if requirements:
            print("pydn: installing dependencies...", file=sys.stderr)
            setup_step(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--",
                    *requirements,
                ],
                "installing dependencies",
            )

        pointer = venv / ".ready"
        pointer.write_text(venv.name + "\n", encoding="ascii")
        complete = True
        pointer.replace(cache_dir / "ready")
        return python
    finally:
        # Publishing moves the pointer out of the venv, so one left behind means
        # the venv is unused. A venv must survive an interrupt after the move.
        if not complete or pointer.exists():
            shutil.rmtree(venv, ignore_errors=True)


def exit_status(returncode: int) -> int:
    return 128 - returncode if returncode < 0 else returncode


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        filepath = pathlib.Path(args.file).resolve()
        requirements = read_dependencies(filepath)
        cache_root = pathlib.Path.home() / ".cache" / "pydn" / "venv"
        cache_dir = cache_root / environment_key(filepath, requirements)
        python = prepare_environment(cache_dir, requirements, offline=args.offline)
        # Preserve the spelling of the script path in sys.argv[0], unless it
        # would be mistaken for CPython's special stdin filename.
        script_path = args.file if args.file != "-" else str(filepath)
        result = subprocess.run([str(python), "--", script_path, *args.script_args], check=False)
        return exit_status(result.returncode)
    # pathlib raises RuntimeError for an unknown home directory or, before
    # Python 3.13, a symlink loop.
    except (
        OSError,
        PydnError,
        RuntimeError,
        SyntaxError,
        UnicodeError,
        tokenize.TokenError,
    ) as exc:
        print(f"pydn: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
