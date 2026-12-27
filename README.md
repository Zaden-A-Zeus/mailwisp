# Mailwisp

[![Tests](https://github.com/Zaden-A-Zeus/mailwisp/actions/workflows/test.yml/badge.svg)](https://github.com/Zaden-A-Zeus/mailwisp/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/LICENSE)

Suggest a folder for an email, correct the suggestion and teach Mailwisp your own folders. Everything runs on your CPU with Python 3.10+ and the standard library. The bundled English model is 575 KB compressed.

**Early research release.** Mailwisp works on text or exported messages. It has no mailbox connection and never moves, deletes or sends mail. Use it to suggest labels for review. It can confidently misclassify messages and cannot determine whether an email is safe.

## Try it in a minute

1. [Download mailwisp.pyz](https://github.com/Zaden-A-Zeus/mailwisp/releases/latest/download/mailwisp.pyz) into a folder you can write to.
2. Open a terminal in that folder. On Windows you can use `py` in place of `python3`.
3. Run the demo, then try your own text.

```sh
python3 mailwisp.pyz --demo
python3 mailwisp.pyz --interactive --profile my-inbox.json
```

Try **Flight to Perth** with the message **Your boarding pass for tomorrow's flight is attached**. Enter `Work trips` to teach a new folder. Repeat the example to see the change. Press Enter at the folder prompt to skip training or at the subject prompt to quit.

Use the same profile next time to keep learning. Omit `--profile` for a session that saves nothing. A profile stores folder names and weights for hashed words and word pairs. Someone with the file could infer sensitive terms. Keep it private, use one writer at a time and remove it to forget all corrections.

## Use it in Python

Install the wheel from the [first release](https://github.com/Zaden-A-Zeus/mailwisp/releases/tag/v0.1.0) in a virtual environment.

```sh
python -m pip install https://github.com/Zaden-A-Zeus/mailwisp/releases/download/v0.1.0/mailwisp-0.1.0-py3-none-any.whl
```

```python
from mailwisp import Sorter

sorter = Sorter()
subject = "Invoice due"
body = "Please pay invoice 182 by Friday."
print(sorter.predict(subject, body)["folder"])  # finance

sorter.learn(subject, body, "Studio expenses")
sorter.save_profile("studio.json")

personal = Sorter(profile="studio.json")
print(personal.predict(subject, body)["folder"])  # Studio expenses
```

Load a sorter once and reuse it. Each `learn` updates a separate linear model in memory. Only `save_profile` writes it to disk, replacing the destination. An example can change future suggestions for similar text.

## Use it in a pipeline

The wheel installs the `mailwisp` command. The standalone download accepts the same arguments via `python3 mailwisp.pyz`.

```sh
mailwisp --eml message.eml
mailwisp --eml message.eml --profile studio.json --learn "Studio expenses"
mailwisp --profile studio.json < messages.jsonl > suggestions.jsonl
```

For JSON Lines, give each line a `subject`, a `body` or both. The CLI prints one result per non-empty input line. A malformed line stops the stream with a nonzero exit code. The `--learn` option accepts one message at a time.

```json
{"subject":"Invoice due","body":"The outstanding balance on invoice 182 is $74.50. Please pay by Friday."}
```

```json
{"folder":"finance","review":false,"margin":0.762879}
```

* `folder` is the best suggestion or `null` if no features match.
* `review` flags close scores, fewer than four recognised words or a suspicious prediction. An unflagged suggestion can still be wrong.
* `margin` is the gap between the two highest scores. It is not a probability.

The built-in folders are `events`, `finance`, `hiring`, `newsletter`, `personal`, `promotion`, `support`, `suspicious` and `travel`. Custom names are case-sensitive. The Python helper `read_eml(path)` returns a subject and plain-text body. The reader skips attachments and HTML, so HTML-only mail uses the subject alone. Exports are limited to 10 MiB. Prediction uses the first 512 subject characters and 6,000 body characters.

## Research question

How quickly can a small sorter adapt to a different writing style? We tested a fixed set of 250 synthetic emails. Starting from a model trained on 2,767 examples, we taught it 50 more messages one at a time. Average accuracy rose from 38.8% to 90.6% over five draws. Some intermediate updates made accuracy worse.

The shipped model already incorporates one 50-example draw through batch training. It scored 86.0% on that panel before any personal corrections. These results describe synthetic benchmarks, not the accuracy you should expect in an inbox.

[Reproduce the experiments](https://github.com/Zaden-A-Zeus/mailwisp/tree/main/research) · [Data sources](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/NOTICE.md) · [Contribute](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/CONTRIBUTING.md)

## Roadmap

1. Measure errors on future messages and unseen senders with a local evaluation tool that reports aggregate counts.
2. Find which corrections help most, and measure whether they degrade earlier folders.
3. Test a read-only integration that previews suggestions before anyone enables automatic filing.

Code and classifier released under the [MIT licence](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/LICENSE).
