# Independent disproof

Reviewed `e224b7da7625deedc07cc61455c7e846e1072ee3`

Survived 1 / Disproved 0 / Vetoed 2

All three observations reproduced. Only A1 qualifies for a change.

## A1 (survived) Failed publication leaves an unused environment

`src/pydn/__main__.py:128-133`

Two offline attempts with real venv creation and only Path.replace forced to raise PermissionError left two distinct env-* directories. Each contained .ready, pyvenv.cfg and the interpreter. Neither attempt produced a cache hit. The complete flag at line 128 disables cleanup before publication succeeds. main converts the error to status 1, so retries repeat the disk leak.

A valid ready pointer short-circuited setup in a control run. Preserve concurrent publishers and any previous pointer. Clean only a definitely unpublished environment. Moving the flag after replace alone risks deleting a published environment if interrupted immediately after the rename. Test both failure and post-rename interruption.

## A2 (vetoed) Missing targets mask invalid pointer names

`tests/test_pydn.py:60-67`

The existing pointer test still passed with re.fullmatch forced true. An invalid directory name with both required files present returned None normally and returned the interpreter under the same mutation. The missing files mask the name check in the current fixtures.

This is a coverage gap only. The shipped check rejects the complete invalid fixture. Keep the existing cases, including decoding and file presence checks. No runtime bug or redundant test was demonstrated.

## A3 (vetoed) The invalid script fixture is written twice

`tests/test_pydn.py:195-197`

Both calls wrote identical content. Suppressing the second write in memory and checking the file contents left both CLI subtests passing, including status, stderr, stdout and cache assertions. The first call targets missing.py and does not change invalid.py.

Hoisting one tiny write leaves both subprocesses and all assertions intact. The duplication is real but the change is low-signal churn with no demonstrated material speedup.

## Cross-checks

All 13 unmodified tests passed offline on Linux with Python 3.12.14 in 11.943 seconds. Targeted checks used temporary directories and in-memory patches.

The package initializer is empty. The console entry point and python -m pydn both call main, which calls prepare_environment and relies on cached_python. Preserve every recorded symbol and signature, CLI arguments, dependency parsing, cache reuse, offline behavior and exit statuses. The sample uses no helper APIs.

No victim sleeps exist. The 60-second subprocess timeout at tests/test_pydn.py line 164 bounds execution and stays unchanged.

Supplementary leads are outside the three audit findings. Recomputing the paired log interval from 12 pairs in 10wh.md gives a lower bound of 1.473636x, below 1.5x. The prototype assumes a fixed interpreter and fixture.

The six CI jobs cover two systems and three Python versions. Cancellation savings in ci-wins.md depend on overlapping PR runs. No deterministic savings were established. Keep push and PR coverage and actions.lock unchanged.

WORKFLOW_ACTIONS_LOCK_NEEDED: no
