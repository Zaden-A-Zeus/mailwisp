# Mailwisp

[![Tests](https://github.com/Zaden-A-Zeus/mailwisp/actions/workflows/test.yml/badge.svg)](https://github.com/Zaden-A-Zeus/mailwisp/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/LICENSE)

Suggest a folder for an email, correct the suggestion and teach Mailwisp your own folders. Everything runs on your CPU with Python 3.10+ and the standard library. The bundled English model is 575 KB compressed.

**Early research release.** Connect Gmail or another IMAP inbox in read-only mode, use exported mail, or practise with fictional messages. Mailwisp never moves, deletes or sends mail. Review its suggestions. It cannot determine whether an email is safe.

## Teach it your first 50 emails

[Download mailwisp.pyz](https://github.com/Zaden-A-Zeus/mailwisp/releases/latest/download/mailwisp.pyz). Open a terminal in your downloads folder and run the following command. On Windows you can use `py` instead of `python3`.

```sh
python3 mailwisp.pyz
```

1. Choose Gmail, another IMAP provider, a folder of .eml files or **Practice**. Live mode reads only headers and disconnects before training. Sign-in requires a supported app password. See [setup and permissions](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/INTEGRATIONS.md) before connecting.
2. Accept the built-in folders or enter your own list. Pick a folder number for each email. Press Enter to accept a suggestion, `s` to skip, `u` to undo or `q` to finish later.
3. After 50 labels, press `t` to check up to ten predictions without seeing them first, or press Enter to preview them. Your labels train a local model. Your actual inbox stays unchanged.

Setup saves each choice in `~/.mailwisp/profile.json` unless you choose practice. Keep profiles private. Use `--profile work.json` for a separate inbox. Run `--preview` for a read-only look at recent suggestions.

**Building a client or an agent?** Use the [JSON Lines onboarding protocol and Python adapters](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/INTEGRATIONS.md#agent-mode). No interactive login is required when your application already supplies messages.

## Use it in Python

Install the wheel from the [0.6.0 release](https://github.com/Zaden-A-Zeus/mailwisp/releases/tag/v0.6.0) in a virtual environment.

```sh
python -m pip install https://github.com/Zaden-A-Zeus/mailwisp/releases/download/v0.6.0/mailwisp-0.6.0-py3-none-any.whl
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
base, updated = personal.predict_pair(subject, body)
print(base["folder"], updated["folder"])  # finance Studio expenses
```

Load a sorter once and reuse it. Each `learn` updates a separate linear model in memory. Only `save_profile` writes it to disk, replacing the destination. Use `predict` for a single suggestion or `predict_pair` to see the original model and the personalised result side by side. Both predictions share one pass through the base classifier.

## Use it in a pipeline

The wheel installs the `mailwisp` command. The standalone download accepts the same arguments via `python3 mailwisp.pyz`.

```sh
mailwisp --eml message.eml
mailwisp --eml message.eml --profile studio.json --learn "Studio expenses"
mailwisp --profile studio.json < messages.jsonl > suggestions.jsonl
```

For JSON Lines, give each line a `subject`, `body` or `sender`. Mailwisp recognises `Team <team@example.test>` and `team@example.test` as the same mailbox. A sender alone can match a personal correction and always gets a review flag. The CLI prints one result per non-empty input line. A malformed line stops the stream with a nonzero exit code. The `--learn` option accepts one message at a time.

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

## Check whether personalisation helps

After setup, press `t` and choose a folder for each of up to ten remaining messages. Mailwisp hides its prediction until scoring is complete and reports how often it agreed with you. When you start with the built-in folders, the check also tells you how many mistakes your lessons fixed and how many they introduced. Your saved profile stays unchanged.

Did the last 40 lessons help? Run `mailwisp --evaluate --compare-after 10 < labelled.jsonl` to [compare 10 and 50 lessons](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/INTEGRATIONS.md#compare-two-lesson-counts) on the same later messages. Check how many mistakes the extra lessons fixed or introduced, including for unfamiliar senders and folders taught early.

Already have a labelled export? Run `mailwisp --evaluate < labelled.jsonl`. It learns from the first 50 distinct examples in memory and scores the rest against the original model and two simple rules. Check `personalisation` for gains and losses across all scored messages and `unseen_sender_personalisation` for senders absent from training. The report contains aggregate results only. See the [evaluation guide](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/INTEGRATIONS.md#evaluate-a-labelled-export) for the input format and limitations.

If you chose only your own folders during setup, use `mailwisp --evaluate --custom-only` with a leading folder list as shown in the [custom folder guide](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/INTEGRATIONS.md#evaluate-custom-folders). This keeps built-in folders out of the predictions.

## Research question

How quickly can a small sorter adapt to a different writing style? We tested a fixed set of 250 synthetic emails. Starting from a model trained on 2,767 examples, we taught it 50 more messages one at a time. Average accuracy rose from 38.8% to 90.6% over five draws. Some intermediate updates made accuracy worse.

The shipped model already incorporates one 50-example draw through batch training. It scored 86.0% on that panel before any personal corrections. These results describe synthetic benchmarks, not the accuracy you should expect in an inbox.

[Reproduce the experiments](https://github.com/Zaden-A-Zeus/mailwisp/tree/main/research) · [Data sources](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/NOTICE.md) · [Contribute](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/CONTRIBUTING.md)

## Roadmap

1. Use the new evaluation tools to improve accuracy for unfamiliar senders.
2. Find which corrections help most, and measure whether they degrade earlier folders.
3. Add native OAuth sign-in for more providers and keep mailbox changes opt-in.

Code and classifier released under the [MIT licence](https://github.com/Zaden-A-Zeus/mailwisp/blob/main/LICENSE).
