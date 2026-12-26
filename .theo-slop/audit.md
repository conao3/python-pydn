# Stage 1 audit

Audit only, pending independent verification. All four Python files reviewed in full.

## A1 Failed publication leaves an unused environment

`src/pydn/__main__.py:128-133` (bug)

complete becomes true before pointer.replace succeeds. A PermissionError leaves env-*/.ready and the entire environment on disk with no usable pointer. Each retry can accumulate another copy.

Force replace to fail after setup. Check cleanup of the unpublished directory and preservation of any previous ready pointer. Account for interruption immediately after successful replacement before changing the cleanup guard.

## A2 Missing targets mask invalid pointer names

`tests/test_pydn.py:60-67` (coverage gap)

The traversal and absolute names have no fixture with pyvenv.cfg and an interpreter. Forcing re.fullmatch to succeed still passes the whole test. The malformed bytes and missing environment cases have separate value.

Create a directory named invalid under the temporary cache with both required files. A ready pointer naming invalid must be rejected even though both files exist. Keep the existing cases.

## A3 The invalid script fixture is written twice

`tests/test_pydn.py:195-197` (duplicated setup)

Both subtests write identical invalid.py contents. The missing.py case reads a different path and leaves the fixture untouched.

Check that writing invalid.py once before the loop retains both error paths and cache assertions.

## Other checks

All 13 tests have observable failure conditions. The CLI helpers centralize process isolation, output diagnostics and fixture encoding. Comments explain platform behavior or cache invariants. No dead paths or fixed sleeps found. The 60-second subprocess timeout is a limit on execution.

## Reproduction for A1 and A2

Run from the repository root. Success confirms the leak and the surviving mutation.

```sh
PYTHONPATH=src:tests python -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pydn import __main__ as p
import unittest
with TemporaryDirectory() as tmp, patch.object(p,"setup_step"), patch.object(Path,"replace",side_effect=PermissionError):
    root = Path(tmp)
    try:
        p.prepare_environment(root, [], offline=True)
    except PermissionError:
        assert len(list(root.glob("env-*/.ready"))) == 1
        assert p.cached_python(root) is None
    else:
        raise AssertionError
with patch.object(p.re,"fullmatch",return_value=True):
    suite = unittest.defaultTestLoader.loadTestsFromName("test_pydn.DependencyTests.test_reject_invalid_cache_pointer")
    assert unittest.TextTestRunner().run(suite).wasSuccessful()
PY
```
