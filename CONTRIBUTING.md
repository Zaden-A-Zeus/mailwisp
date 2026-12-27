# Contributing to Mailwisp

A useful first contribution is an invented message the model gets wrong. Include the expected folder, actual suggestion, Python version and whether you used a profile. Use fictional details throughout. Never attach inbox exports, real messages, headers, personal profiles, credentials or private model files to public issues or pull requests.

## Local development

From a clone with Python 3.10 or newer, run

```sh
python -m mailwisp --demo
python -m unittest discover -v
python scripts/standalone.py
python dist/mailwisp.pyz --demo
```

No installation is needed. To test an installed copy, create a virtual environment and run `python -m pip install .` there. The standalone builder includes only the named runtime files. The optional [research tools](research/README.md) use a separate dependency list.

Keep prediction and correction offline. Add regression tests for behaviour changes and check that a saved profile still loads. For accuracy claims, include the split, number of examples, per-folder errors and whether the evaluation set influenced development. A useful experiment measures both the precision of unflagged predictions and what fraction of messages receive them.

## GitHub release process

A push to main, a pull request or a manual run of **Tests** builds the source archive, wheel and standalone app once. The same files are tested on Linux, macOS and Windows. Pull requests cannot publish.

To release a meaningful change, add a user-facing note at `releases/vX.Y.Z.md` and bump the stable version in `pyproject.toml` in the same commit. Keep the README installation example current. Leave the version alone for ordinary development commits. The release job only runs on the original repository's main branch after every test passes. It checks the current branch tip and published version, publishes the verified files with checksums and downloads them again to verify delivery. Never reuse an existing tag. If a run is interrupted, inspect any draft before retrying the Tests workflow on main.

To rehearse locally, activate a fresh Python 3.12 virtual environment, install `build`, then run these commands from a clean checkout. Move any earlier `dist/release` bundle aside first. The checker installs the tested wheel into the active environment.

```sh
python scripts/package_release.py
python scripts/check_release.py
python -I -m unittest discover -s tests -v
```
