# Open repository observatory

Reproducible inventory of pinned Python repositories and tests of observable behavior. The two example revisions are reviewed explicitly. No arbitrary project input is executed. New test targets require code review, a pinned commit, and separate approval of their tests.

On Python 3.12 use `python observe.py retry path/to/bare/repo report.json`. The output is a structural index, not a proof of coverage. The workflow compares the checked out files with Git objects, runs upstream tests and independent examples in separate reports, and publishes versioned observations. The tests use a modern dependency set rather than recreating historical build environments.
