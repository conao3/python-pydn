# Tests workflow

One opportunity in `.github/workflows/tests.yml`. No workflow edits. WORKFLOW_ACTIONS_LOCK_NEEDED: no

## Cancel superseded PR checks

The workflow has no concurrency group. Group pull requests by workflow name and PR number and enable cancellation for that event only. Use a unique run ID for other events so pushes remain independent.

A replacement arriving halfway through all six test steps could save about **78.86 runner-seconds** on the obsolete revision (6 x 0.5 x 26.286094 seconds). The per-job proxy is the median of ten local Linux Python 3.12 runs, range 19.661 to 31.681 seconds. Actual savings depend on remaining work and cancellation latency. There is no saving for non-overlapping runs. This estimate excludes queue time, checkout and interpreter setup. Hosted runner timings vary by OS and Python version.

## Coverage and limits

Ubuntu and Windows each cover Python 3.11, 3.14 and 3.15. A same-repository PR update can trigger both push and PR runs. The branch head and merge result can differ, so keep both checks. No duplicate build within a job.

The suite uses the standard library, local wheels and fresh isolated environments. There is no dependency download, Nix or Cargo build, source-built tool or single-job cap. Caching fixture environments would bypass cold-cache assertions. Checkout and setup-python use release tags matching actions.lock.

No explicit job timeout. A job limit would bound stalled runs. The CLI helper already limits individual calls to 60 seconds. No normal execution savings attributed to timeouts.
