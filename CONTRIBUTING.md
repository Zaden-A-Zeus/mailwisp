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
