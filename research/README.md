# Mailwisp experiments

[Quick start](../README.md) · [Batch results](results.json) · [Online results](online.json)

## What worked

A TF-IDF vectorizer learns 18,000 words and word pairs from scratch. A linear support vector machine learns each folder's weights. We count the subject twice and truncate the subject and body at 512 and 6,000 characters. The compressed JSON export includes vocabulary, inverse document frequencies, weights and biases. Its in-memory size is larger. Training checks exported scores against scikit-learn on the calibration set.

The paired experiment uses the same 250 emails per column across all methods. Percentages measure agreement with the supplied folder including predictions marked for review.

| Method | Familiar styles | Different style |
|---|---:|---:|
| Small model, original training set | 99.2% | 38.8% |
| Qwen2.5 7B on every email | 69.6% | 81.2% |
| Small model with 50 labels from Qwen | 99.2% | 79.2% |
| Small model with 50 dataset labels | 99.2% | 87.0% |
| Same model, Qwen replaces least confident 20% | 89.1% | 84.0% |
| Small model with 10 dataset labels per new-style folder | 99.2% | 77.5% |

Adapted rows average five draws of examples (seeds 7–11) against one fixed test panel. For the 50 dataset labels condition, accuracy on the changed style ranged from 86.0% to 88.8%. The shipped model is the first draw, which got 215 of 250 correct. Of 230 unflagged predictions, 26 were wrong. The review threshold selected to reach 98% on calibration clearly does not transfer.

The Qwen comparison uses Ollama's local qwen2.5:7b (ID prefix 845dbda0ea48), one zero-shot prompt, greedy decoding and an integer output constraint. It has no examples of the folder policy. The comparison tests these particular setups, not the capacity of all language models. The fallback experiment replays cached Qwen predictions on a batch ranked by margin. It differs from the demo's review flag. Timing in results.json measures warm in-process predictions for the small model and local HTTP round trips for Qwen, so their ratio is not a hardware acceleration estimate.

## Data and split

Both datasets contain synthetic English messages. Neither contains this user's mail.

* [Email Triage Action Seed](https://huggingface.co/datasets/weijianzhg/email-triage-action-seed) provides six categories. Meeting requests map to events, customer support to support and phishing to suspicious. We ignore actions and priority.
* [Multiclass Email Classification](https://huggingface.co/datasets/imnim/multiclass-email-classification) adds newsletter, promotion and hiring to the main pool. Business and reminder tags are ignored. We keep only messages with exactly one remaining label. Events and invitations, finance, personal, support and travel form a separate test of how well the original five corresponding categories carry over to this source.

The original training, calibration and test sets contain 2,767, 692 and 756 emails. Normalised subjects are grouped across splits, and the benchmark checks for identical bodies. The changed style has 1,322 emails before sampling. Its paired test panel has 103 normalised subjects. Similar templates can still appear under different subjects. The two panels have different label mixes and the definitions overlap imperfectly. The change in accuracy reflects all these factors.

For adaptation, reserve all test subjects, shuffle the remaining pool, keep one message per subject, then take 50. Compare the supplied labels with predictions from Qwen on those same messages. We also sample 10 per category separately. The labels are synthetic proxies for feedback. The experiments are exploratory and the test panel was examined during development.

## Learning one example at a time

The online experiment starts from the original 2,767-message model, before the 50 extra examples in the distributed classifier. Each correction creates a normalised sparse vector of hashed words and word pairs. The algorithm projects the scores towards a unit margin between the chosen folder and its strongest rival, repeating up to the number of candidates. The base model stays fixed. An unseen folder starts with a score of −1 and only participates when a learned feature matches.

Across five draws the classifier got 223, 225, 223, 231 and 230 of 250 correct after 50 labels, averaging 90.56%. This measures adaptation on one synthetic panel. Some updates hurt accuracy, and the experiment does not measure retention on previous folders or the quality of new custom labels. The profile grows with the number of distinct features. Median in-memory teaching time was about 0.19 ms on a Core i9-13900KF, excluding profile persistence.

## Reproduce from the repository root

Use a Python 3.12 virtual environment. Training and evaluation fetch the two pinned datasets into the ignored data directory if absent and verify their digests. The checked-in Qwen cache contains request hashes, folder predictions and timings for synthetic examples. Replay requires no GPU.

```sh
python -m pip install -r research/requirements.txt
python -m research.train
python -m research.benchmark
python -m research.online
```

Training writes `data/trained.json.gz`. Use `python -m mailwisp --model data/trained.json.gz --demo` to try it. Batch evaluation writes `data/results.json`. The online experiment prints JSON to stdout. Hardware and load affect timings.

To repeat the optional Qwen run, set aside `research/qwen.jsonl`, then run `python -m research.teacher` with Ollama and qwen2.5:7b available locally. It sends pinned synthetic examples to localhost. Rerun the batch benchmark to use the new cache. Keep the original cache for comparisons.

For batch training with extra examples, pass `--feedback /path/to/feedback.jsonl --output /path/to/private.json.gz` to `python -m research.train`. Supply strings named `subject`, `body` and `label` on each line, using built-in labels. This mode rebuilds the vocabulary and may include private words in the model. Keep both files outside the repository. The ordinary CLI supports custom labels without these research dependencies.

## Next experiment

Test whether active learning beats 50 random corrections. Compare subject diversity, sender rules, a small pretrained text encoder, and asking about the smallest margins. Use consenting, locally evaluated inboxes, split by time and thread, and report performance on unseen senders. Measure how much mail can be filed at a fixed precision, plus how many important messages would be hidden. Keep every decision in shadow mode until those rates are acceptable. A proposed target is 99% precision on at least half of incoming mail. Colab would be useful for encoder training on public data once the evaluation is in place.
