[中文](storage.md) | English

# Saving, Recovery, and Version-Bound Summaries

Run the following commands from the repository root. Output must use a host-authorized root; the examples use the current repository root. `pwd -P` yields the real path — macOS's `/tmp` is a link, so use `/private/tmp` explicitly. The tool never infers write permission from investigation roots.

```sh
TASK_ROOT="$(pwd -P)"
python3 assets/system-understanding/scripts/understanding_store.py save "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT" --record assets/system-understanding/contracts/examples/minimal.json --expected-version 0
python3 assets/system-understanding/scripts/understanding_store.py load "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
python3 assets/system-understanding/scripts/understanding_store.py render "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
python3 assets/system-understanding/scripts/understanding_store.py summary-status "$TASK_ROOT/.boundwright/understanding/demo" --authorized-root "$TASK_ROOT"
```

`save` requires expected-version=0 the first time; afterwards it must receive the actually loaded snapshotVersion. If the example directory already exists, load first — never repeat the first save verbatim. save does not modify the passed object and returns a new snapshot; render is an independent derived step whose failure does not roll back the snapshot. summary-status compares the current snapshot's generated content with the existing Markdown; false means missing, stale, edited, or unreadable safely; you may re-render, but never edit the Markdown to fix the authoritative record.

Storage layout: `CURRENT.json` only points to `snapshots/snapshot-NNNNNNNN.json` and binds the digest, work identity, and version. Reading a record trusts only the pointer. An interruption before the atomic replace may leave temporary files or orphan snapshots; they are never auto-promoted to current and version numbers are never reused. If an error is reported during directory sync, reload to determine the pointer's actual version — never presume failure or success. A corrupt pointer/snapshot is an error; never guess another file as current; old snapshots can be recovered manually after validation in a copy, with the recovery source recorded separately.

The write lock only restricts saving and does not block continuation reads. A hard process exit may leave `.writer.lock`; load still returns the last persisted version. First check the PID inside the lock and the host process state, confirm there is no active writer, then manually remove the lock and retry with the loaded version. The tool never auto-deletes locks on a timeout. Do not hand the working directory to untrusted processes to rewrite concurrently; this is not a multi-user storage service.

In Python, after adding `assets/system-understanding/scripts` to sys.path:

```python
from understanding_store import load, save, render
from understanding_records import add_source, confirm, freeze, revise
record = load(authorized_root, directory)
# source includes the required fields actor/date/scope/statement/representation/synthetic/intent.
record = add_source(record, source)
# Ordinary approval only confirms; freeze only on an explicit freeze with a determinable scope.
record = freeze(record, ["cancel@1"], source["id"], "the shown cancellation rules", ["batch rules open"])
new = save(authorized_root, directory, record, expected_version)
render(authorized_root, directory)
```

Record APIs return copies and never save by themselves. `revise(record, key, changes, source_refs, reason)` keeps the old content and freezes, adding a new version and impact records; explicit relatedEntryRefs propagate review-needed. Unrelated entries are unchanged; unknown dependencies go into handoff.limitations. `rename_module` keeps the module id; `restructure` uses split/merge with the new modules' complete objects and the new ownership of all current entries, keeping retired modules, the questions' old associations, and the frozen old baselines. New versions never inherit freezes, and review-needed questions cannot auto-close just because ordinary new evidence exists.

Continuation needs only the working directory and the explicitly listed materials. First load to confirm the version, then check/rebuild the summaries:
- `overview.md` shows the module index (with status and `relatedModuleIds`), the cross-module relationship mapping (`kind=connection`), project phases and planning (`kind=plan`), and every current entry's `[kind]`, `relatedModuleIds`, `relatedEntryRefs`, three-dimensional states, and review/freeze markers, supporting direct back-checking of relationships and phase basis by module identifier, without promoting candidate drafts to confirmed.
- `handoff.md` summarizes the location of the three business deliverables (agreed/candidate/retired modules, the relationship mapping, and project-phase references), answered and open questions, the frozen baseline, review-needed impacts, and the objective downstream boundary (declaring the work record is only module 2 process material, not equivalent to the module 3 standard understanding model, and not auto-approving module 4 document expression), expanding JSON sources by id.

Conversations never persisted cannot be recovered; you must state "the last persisted version is N; content after it is not confirmed saved", and must not patch chat memory into an established record.
