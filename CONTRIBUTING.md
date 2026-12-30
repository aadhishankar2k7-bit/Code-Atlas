# Contributing to Code Atlas

Use Python 3.12 and the [source setup](README.md#run-from-source). Keep graph analysis local, read-only and reproducible.

1. Reproduce the issue with a small, synthetic example. Remove credentials, client data and identifying paths.
2. Add a focused test under `tests/`. Cover ambiguous or unsupported references alongside the positive case. Relationship changes should have a source location and a reason.
3. Run `python -B -m unittest discover`. For interface changes, check both bundled codebases, a small window, keyboard navigation, and light and dark themes. Test the edited flow with no internet connection.
4. Describe the observed result, remaining limitations and test steps in the pull request. Include a screenshot for visible changes.

Use Ruff with a 100-character line length for Python and Prettier with print width 100 for web assets. Preserve dependency notices. Keep generated packages in `dist/`. Avoid real workspaces in issues and commits because they include project source.
