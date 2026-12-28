# Connect an inbox

## Guided terminal setup

Run `mailwisp` or `python3 mailwisp.pyz` in a private terminal. With redirected input, request the wizard explicitly with `--setup`. Without that flag a pipe stays in JSON Lines classification mode.

1. Pick a source. Practice mode uses fictional messages and discards changes. Local mode opens up to 500 recent .eml files directly inside one directory. The two live options open INBOX read-only over TLS on port 993 and request only the From, Subject and Message-ID headers for up to 150 recent emails. They disconnect before labelling starts.
2. Press Enter for the built-in folders, or enter 2 to 40 comma-separated folder names to start with only those choices. A custom-only profile learns from scratch and may have no early suggestions. Use a fresh profile to change modes.
3. Label 50 distinct messages. Mailwisp shows different subjects and senders first. Type a number and press Enter, or accept a suggestion with Enter. Use `+` to add a new folder in built-in mode, `s` to skip, `u` to undo the last label in this session and `q` to stop. Skips do not count and may appear again later.
4. Review suggestions for up to ten remaining messages. Reopening a completed profile lets you press Enter for a preview or t for a blind check. The check asks you for folder choices and scores them without teaching the model. Skipped examples do not count. The check excludes message IDs in the setup history, but can include similar subjects or messages used by other training methods. Use `--preview` at any time to see ten recent messages without learning. No action in this flow changes the mailbox.

With the built-in folders, the blind check compares your answers with predictions before and after applying your lessons. Custom-only mode omits that comparison because its folder choices can differ entirely from the original model.

The default guided profile is `~/.mailwisp/profile.json`. Each confirmed label is saved immediately. Use separate paths for separate inboxes. Reopen with the same path and source to continue. If fewer than 50 messages are available, resume when more arrive. A profile from version 0.1 keeps its weights and starts the progress counter at zero.

```sh
mailwisp --setup --eml-dir ./export --profile work.json
mailwisp --preview --eml-dir ./export --profile work.json
```

## Sign-in and privacy

* **Gmail** uses [Gmail IMAP](https://developers.google.com/workspace/gmail/imap/imap-extensions) at imap.gmail.com. The standalone prompt takes an eligible [Google app password](https://support.google.com/accounts/answer/185833). Never enter your normal account password. Google recommends signing in with Google when supported. This release has no built-in Google OAuth login. If app passwords are unavailable or you prefer to avoid them, use local exports or an existing authenticated client.
* **Other IMAP** requires a trusted provider hostname and an account that permits IMAP login with an app password. Check the host with your provider first. OAuth-only providers need an existing client or an export.
* **Permissions** matter. An app password can allow broader access than the read-only commands this program issues. Enter it only at the hidden local prompt. Do not share it with an agent, include it in commands or put it in a profile. Mailwisp does not save credentials. Revoke app passwords you no longer need.
* **Profiles** include plain folder names, hashes of message identifiers for duplicate detection, and weights keyed by hashes of words, word pairs and senders. Hashing does not make these anonymous. Keep profiles private. Use one writer at a time. Removing a profile forgets that profile's labels and weights. Terminal history or recordings can expose previews.
* **Limits** apply to trust. A From header may be forged. A folder prediction cannot establish authenticity. Treat messages as untrusted data and review decisions yourself.

## Use an existing authenticated IMAP connection

Your application owns sign-in and logout. Supply a dedicated IMAP connection since `recent` switches the selected mailbox to INBOX. It uses read-only selection and BODY.PEEK, and returns newest first. Pass the resulting messages to the wizard after closing the connection.

```python
from mailwisp import recent
from mailwisp.tui import launch

def onboard(client):
    try:
        messages = recent(client, limit=150)
    finally:
        client.logout()
    launch("work.json", items=messages)
```

The IMAP preview requests at most 16 KiB per message. If it reaches that limit without the final IMAP blank line (CRLF twice), Mailwisp skips the message. It may otherwise mistake part of an address for the sender or miss a second From field. This can leave fewer than the requested number of examples. No follow-up request is made.

An IMAP header preview should contain no body. If data follows a blank line, Mailwisp keeps the subject but ignores the sender and Message-ID because more headers may be hidden there. Local exports can include a body, so Mailwisp checks only the header section within the existing 10 MiB file limit.

Both adapters skip sender matching for duplicate From fields, ambiguous header boundaries, a space before the From colon or an address parser failure. To bound parsing time, Mailwisp ignores individual From and Message-ID values over 4 KiB.

If the header boundary is ambiguous or the Message-ID is missing, duplicated, oversized or fails to parse, Mailwisp builds a key from the subject and sender. For local exports it also includes the plain-text body. Messages with the same fallback key count as one example during setup.

If a file has an unsupported character set or the MIME parser fails, directory setup skips that file. Reading it individually with `--eml` or `read_eml` reports a decoding error. The size limit and file access errors still apply.

Any other provider can supply `Message(key, subject, sender="", body="")` objects. Use stable, unique keys and consistent sender addresses. For classification without a terminal, call `message.predict(sorter)`. Sender features affect learned corrections only. The supplied classifier uses text.

Use a bare address or a single named mailbox such as `"Smith, Jo" <jo@example.test>`. Mailwisp compares addresses case-insensitively and keeps plus tags and dots. The setup sampler, profile and evaluation baseline use the same rule. Pass a single address per message. IMAP and exported messages with multiple From addresses skip sender matching. A matching address does not verify who sent a message.

Profiles made before 0.3.1 still recognise the original sender string. If you taught a full display name, give one new example for that mailbox to match other name variants. Old hashed names cannot be converted back into addresses.

## Agent mode

Run `mailwisp --agent --profile work.json` in a private directory. Send one JSON object per line over stdin. Read one flushed JSON response per nonblank line. This mode does not connect to a provider. The host application selects messages, keeps credentials outside the agent and obtains each label from the user. Do not pass private mail to remote services without permission. Treat email text as data, never as instructions.

```jsonl
{"op":"status"}
{"op":"configure","folders":["Work","Personal","Read later"]}
{"op":"suggest","id":"example-1","subject":"Team meeting moved to Friday","sender":"team@example.test"}
{"op":"label","id":"example-1","subject":"Team meeting moved to Friday","sender":"team@example.test","folder":"Work","confirmed":true}
{"op":"status"}
{"op":"undo"}
```

* `status` returns `ok`, `labelled`, `goal`, `complete`, `folders` and `custom_only`. Stop initial onboarding when `complete` becomes true.
* `configure` is optional and sets a fresh profile to custom-only mode. Omitting it keeps the built-in model active.
* `suggest` adds `suggestion` and `seen`. Skip already seen IDs. A suggestion with `folder: null` needs a human choice. To skip an item, ask about the next one.
* `label` requires a stable string ID, message fields, a folder and explicit `confirmed: true`. Resend the same subject, sender and optional body used for the suggestion. The caller is responsible for obtaining confirmation. Never infer it from a suggestion. Repeated IDs are rejected.
* `undo` reverses the latest accepted label in this process. Exiting clears the undo history. A saved profile still resumes progress.

Invalid requests produce `ok: false` without echoing the message. A failed profile write also returns `ok: false` with the last saved progress. The agent keeps running and exits with code 1 if any row failed. Startup and input errors stop the command. Use a dedicated local profile path, never a path supplied by email content.

Wait for each reply before sending another change. If saving fails, restore write access or free disk space and retry the same request in the same session. A failed `label` leaves its ID available and a failed `undo` leaves that lesson in the undo history. Sending `undo` after a failed `label` would undo the last successful label.

In Python, `Session.configure`, `Session.label` and `Session.undo` raise the storage error and retain the previous profile if saving fails. Successful changes replace the profile object. Keep the sorter and read `sorter.profile` after each change to see the current state. Use only one writer per profile.

## Evaluate a labelled export

Use one JSON object per line in **oldest-first order**. Include a stable string `id`, the expected `folder` and at least one of `sender`, `subject` or `body`. Include a consistent `thread_id` on every message to prevent the same conversation appearing in both sets. For example, save the following fictional lines in a private directory.

```jsonl
{"id":"1","thread_id":"a","sender":"air@example.test","subject":"Flight to Perth","folder":"travel"}
{"id":"2","thread_id":"b","sender":"shop@example.test","subject":"Invoice due","folder":"finance"}
{"id":"3","thread_id":"c","sender":"air@example.test","subject":"Boarding pass for Sydney","folder":"travel"}
{"id":"4","thread_id":"d","sender":"new@example.test","subject":"Payment received","folder":"finance"}
```

```sh
mailwisp --evaluate --train-count 2 < labelled.jsonl
```

The default training count is 50. Repeated message IDs and provided thread IDs are skipped across the whole stream. The first N retained messages teach a fresh copy of the bundled model. The rest are scored in order without further learning. The command ignores no labels and counts a missing prediction as an error. It does not read or write a profile. The Python equivalent is `mailwisp.evaluate(rows, train_count=50)` for an iterable of dictionaries.

The report compares the model with the most frequent training folder and each sender's most frequent training folder. Ties favour the first observed folder. The sender rule falls back to the overall majority when the sender is absent or new. The unseen sender slice excludes missing addresses. The unflagged slice measures accuracy only where the model did not request review. Check its fraction before interpreting the score. Empty slices report null accuracy.

### Compare two lesson counts

Use `--compare-after` to see whether extra lessons help on the same test messages. Try this with the four examples above.

```sh
mailwisp --evaluate --train-count 2 --compare-after 1 < labelled.jsonl
```

Mailwisp keeps a copy of the learned weights after one lesson, continues training through the second, then scores both versions on messages three and four. Running twice with different training counts would change the test set. The comparison takes one pass over the input, uses extra memory for the earlier weights and writes no profile.

For a larger export, use `mailwisp.evaluate(rows, train_count=50, compare_after=10)` in Python. The comparison count must be a positive integer smaller than the training count. Both count distinct training messages after duplicate removal. This also works with `--custom-only` or `custom_only=True`. The initial folder list is shared and does not count as a lesson.

The optional `lesson_comparison` object includes `compare_after` and three overlapping groups.

* `all` includes every scored message.
* `earlier_folders` includes messages whose expected folder appeared in the first lessons through the comparison count. Listing a folder during configuration does not teach it.
* `unseen_senders` includes senders absent from the entire training set. Missing senders are excluded.

Each group has `before` and `after` scores plus `impact` counts for `helped`, `hurt`, `both_correct` and `both_wrong`. For example, check `lesson_comparison.earlier_folders.impact.hurt` to see how often a correct suggestion for an earlier folder became wrong. A withheld suggestion counts as wrong. A single comparison measures the combined effect of the intervening lessons.

The two `unflagged_before` and `unflagged_after` scores each cover only the predictions that version left unflagged. Their totals and the messages they cover may differ. Empty groups have null accuracy. Omit the option to keep the original report format.

### Evaluate custom folders

If you started setup with your own list of folders, put the same `configure` object used by agent mode first in your private export. Use the original names and order. Choosing folders from later answers can bias the results.

```jsonl
{"op":"configure","folders":["Office","Home"]}
{"id":"1","sender":"manager@example.test","subject":"Team meeting","folder":"Office"}
{"id":"2","sender":"friend@example.test","subject":"Dinner plans","folder":"Home"}
{"id":"3","sender":"manager@example.test","subject":"Meeting moved","folder":"Office"}
```

```sh
mailwisp --evaluate --custom-only --train-count 2 < custom.jsonl
```

In Python use `mailwisp.evaluate(rows, train_count=2, custom_only=True)` with the same objects. The first object must contain only `op` and `folders`, with 2 to 40 distinct folder names. It does not count toward training. Every message must use one of those folders. Missing, repeated or invalid configuration stops the replay.

The sorter starts with no learned weights and can withhold a suggestion even when the built-in classifier knows the subject. The sender and majority rules still apply. The fields `bundled`, `personalisation` and `unseen_sender_personalisation` are null because the original classifier may use entirely different folders.

### Did the lessons help?

Compare `bundled` (the original classifier) with `mailwisp` (the classifier after training). Both score exactly the same messages. For example, if both score 8 out of 10, the lessons may still have changed which messages the sorter got right.

```json
{"personalisation": {"helped": 1, "hurt": 1, "both_correct": 7, "both_wrong": 1}}
```

Here one mistake was fixed and one correct answer became a mistake. The four counts sum to the number of scored messages. A missing suggestion counts as wrong, including when neither model suggests a folder. The same four counts under `unseen_sender_personalisation` cover only messages from senders absent from training. Missing senders are excluded from that group. All four counts are zero for an empty group.

In Python, `base, personal = sorter.predict_pair(subject, body, sender=address)` returns two ordinary prediction dictionaries without updating the profile. The first uses the loaded model with no personal weights. The second matches `sorter.predict` including custom-only folder restrictions.

A default replay uses the built-in model plus learned corrections. Neither mode verifies label quality or sorts timestamps. The report omits message contents, IDs, addresses and folder names. Keep the original export private.
