<p align="center"><img src="docs/assets/banner.png" alt="pydn: Run single-file Python scripts with their dependencies installed automatically" width="880"></p>

<p align="center"><strong>Run single-file Python scripts with their dependencies installed automatically</strong></p>

<p align="center"><a href="https://github.com/conao3/python-pydn/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-pydn?style=flat" alt="GitHub stars"></a></p>

<p align="center"><a href="#installation">Installation</a> | <a href="#usage">Usage</a> | <a href="#how-it-works">How It Works</a> | <a href="#license">License</a></p>

<h1>pydn</h1>

pydn reads dependency declarations embedded in a Python script, installs them into an isolated virtual environment, and runs the script. You don't need a separate requirements file or an activated environment.

## Installation

pydn requires Python 3.11 or later with the standard-library `venv` and `ensurepip` modules.

```sh
pip install pydn
```

Or install from source:

```sh
git clone https://github.com/conao3/python-pydn.git
cd python-pydn
pip install .
```

## Usage

Add one dependency per `# pydn:` comment. The comment must start at the beginning of the line; text inside a string is not a declaration.

```python
# pydn: pyyaml~=6.0.1

import yaml

data = yaml.safe_load("name: John Smith\nage: 33\n")
print(data)
```

```sh
pydn your_script.py
```

Arguments after the script name are for the script, not pydn:

```sh
pydn report.py --format json "December report"
```

Declarations can use pip requirement syntax, including version ranges, extras, environment markers, and direct references. Pip command-line options such as `-r` and `--index-url` are not declarations.

```python
# pydn: requests[socks]>=2.31,<3
# pydn: importlib-metadata>=7; python_version < "3.12"
```

Use `--offline` **before** the script name to skip all dependency installs. It runs a script with dependencies only if its matching environment is already cached. A script with no dependencies can run on a cold cache, using Python's bundled virtual environment support. This flag does not restrict network access by the script itself.

```sh
pydn --offline report.py --format json
```

You can also run `python -m pydn`. The command returns the script's exit status when setup succeeds. If setup fails, pydn exits nonzero without running the script.

## How It Works

- Virtual environments are stored in `~/.cache/pydn/venv/`.
- Each combination of resolved script path, Python interpreter, and dependency declarations gets its own environment. Adding, changing, or removing requirements selects a different cache entry. If you restore earlier declarations, pydn can reuse that earlier environment.
- A cache entry becomes reusable only after the virtual environment and all dependencies are ready. Failed setup is retried on the next normal run.
- Environments from older pydn versions are not reused. To reclaim space or force a fresh install, remove the cache directory when no pydn commands are running.
- Only run scripts and install dependencies you trust: a virtual environment isolates Python packages, not the actions of the script or packages.

## Development

The test suite uses only Python's standard library. Tests that exercise pip use locally generated fixtures and disable package indexes.

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

## License

Apache-2.0
