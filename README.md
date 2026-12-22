# doc-kit

Source-code documentation in Markdown with opencode + Strata, in short sessions
that resume where they stopped. In each repository: `docs/dev/` (developer docs), `docs/manual/` (pre-manual), `docs/sec/` (security doc) and `docs/_doc/` (the agents' state, one folder per kind).

## Install (once)

1. Strata running (`/opt/Strata/run-iq2_xs.sh`) and the key in your environment
   (`STRATA_API_KEY` in `~/.zshrc`).
2. `./install.sh`, which copies:
   - `opencode/agent/doc.md` → `~/.config/opencode/agent/` (the `doc` agent)
   - `opencode/command/*.md` → `~/.config/opencode/command/` (`/doc-plan`, `/doc-next`)
   - `doc-loop.sh` → `~/.local/bin/doc-loop`
   - `opencode/opencode.json` only if you have none. To replace yours (with a backup): `./install.sh --json`
3. Test: `opencode run "say hi" < /dev/null`

## Privacy: the code must only reach the local model

Layers that keep opencode on local models:
- `opencode.json` sets `model` and `small_model` to Strata and
  `enabled_providers` to `strata` and `lmstudio` only, so cloud providers
  (including opencode's free ones) are not available at all. The agents use
  whichever local model you pick (Qwen3.8 or Inkling 2 Mini on Strata).
- `doc-loop` always passes `--model` and refuses non-local models. Pick the model
  with `DOC_MODEL=strata/inkling-2-mini-sq-20` (default: the Qwen3.8 IQ2_XS).
  When it runs on the Strata machine, set `STRATA_LOG` to the Strata log too: the loop
  then stops if that log did not grow during a session (off by default, since
  the log is not reachable from another machine).

Check what a past session used:
`grep -rhoE '"(providerID|modelID)": *"[^"]*"' ~/.local/share/opencode/storage | sort | uniq -c`

## Use in a project

1. `cd` into the repository and open `opencode`.
2. Tab to the `doc` agent and run `/doc-plan`. Review the generated `docs/_doc/dev/PLAN.md`.
3. One item at a time, inside opencode: `/doc-next`.
   Or unattended, in another terminal: `doc-loop /path/to/repo`
4. Follow along: `tail -f docs/_doc/dev/loop.log` and `cat docs/_doc/dev/STATE.md`.

Extra instructions for one session go after the command, e.g.
`/doc-next after this item, commit the docs in English`. The agents only commit
when asked, only files under `docs/`, and never push.

In the loop, the same goes through variables:

    DOC_EXTRA="Prefer short tables" doc-loop /path/to/repo   # added to every session
    DOC_COMMIT=1 doc-loop /path/to/repo                      # one commit per finished item

With `DOC_COMMIT=1` the loop itself commits (not the model): only `docs/`,
never `loop.log` or source code (even if staged), message `docs(dev): <item id> done by doc-loop`.

If the loop stops with "Stuck on the same item", read `STATE.md`, split the item
into smaller pieces in `PLAN.md` and run it again.

`NOTES.md` is loaded into every session, so it is kept to one line per item
(under 4000 characters); the details belong in the module docs. If it grew
too big (projects started with an older kit), run `/doc-notes` in opencode
(`/doc-notes manual` for the pre-manual): it moves missing details into the
module docs, rewrites NOTES.md and keeps a `NOTES.md.bak`. `doc-loop` does
this by itself when NOTES.md passes `NOTES_MAX` (default 4000 characters).

## Comparing models

`strata-bench` measures the model loaded in Strata: prompt reading and writing
speed, using made-up text (no project code). Run it once per model; results
pile up in `~/.local/share/strata-bench.csv`.

    strata-bench                              # with the model already running; 16000-token prompt
    strata-bench 32000                        # a longer prompt
    column -s, -t ~/.local/share/strata-bench.csv

For the doc-kit, prompt reading matters most: every session reads the agent
instructions, PLAN, NOTES and the files of the item.

## Pre-manual (user-facing, no code)

Feature docs for the user manual: only what the user sees and does, no file,
function, variable or endpoint names. Safe to share outside the company once
the checker is clean. Run it after the developer docs exist, since it reads them.

1. In opencode: `/doc-pre-manual-plan`. Review `docs/_doc/manual/PLAN.md`
   (items are user features, not code modules).
2. One feature at a time: `/doc-pre-manual`.
   Or unattended: `doc-loop /path/to/repo --pre-manual`
3. Output goes to `docs/manual/`. Before sharing anything, run
   `pre-manual-check docs/manual` and read every file yourself. The checker
   catches code-shaped text (backticks, file names, snake_case, camelCase,
   paths, URLs); it cannot catch internal product names or business secrets.

## Security document (once per release)

One document, `docs/sec/README.md`: components and licenses, bundled Java and
NSIS, pipeline, installer, network, access, data. It reads the pipeline YAML,
the `.nsi` scripts and `docs/dev/`, so run it after the developer docs exist.
Works for Maven and for Ant/legacy projects; the pipeline does not need to change.

1. In the repository: `doc-sec-collect . [installer.exe] [installer.sha256] [logs.zip] [scan report]`
   Writes `docs/sec/COMPONENTS.md`. With a root `pom.xml` the list comes from
   Maven, plus an SBOM (CycloneDX) in `docs/_doc/sec/input/bom.json`. Without
   one (Ant), it reads every `.jar` in the repository: name, version, license
   as the jar states them, and the SHA-1 to identify the unknown ones.
   For Ant projects, also pass the finished package (`.tar.gz`, `.zip`) or the
   folder of the frozen JDK: `doc-sec-collect . updater.tar.gz`. It is read in
   place, archives inside archives included, so it finds libraries that are
   not in the repository (e.g. in the Java `lib/ext`) and tells which jars ship.
   Pass the installer `.exe` and the zip of "Download logs" as they come from
   Azure (artifact zips too). The `.exe` is opened with `7z`, never run: SHA-256
   checked against the published one, signed or not, files, exact Java version.
   From the logs it picks tool versions, downloads, signing and warnings.
   The extra files are optional; they are copied to that input folder, which
   git ignores. Without the `.exe`, if the pipeline downloads the "latest" Java, pass the
   `release` file of the Java folder of the installed product: it states the
   exact version that shipped, which the pipeline log may not.
2. In opencode: `/doc-sec`. If the session stops halfway, run it again: it
   continues with the sections marked `(pending)`. At the end it keeps a copy of
   the version in `docs/sec/<version>/` (`security_report.md` and `COMPONENTS.md`).
3. Read it yourself and settle the `TODO: verify` lines. Edit `docs/sec/README.md`,
   not the copy, then run `/doc-sec` again or copy the file over by hand.

Example with the Azure log, the installer and its SHA-256, all from the same
pipeline run and with the repository on the branch and commit of that run:

    cd ~/workspace/MyProject                    # terminal, where pom.xml is
    doc-sec-collect . ~/Downloads/azure-log.txt \
                      ~/Downloads/setup_MyProject_1.2.exe \
                      ~/Downloads/MyProject-sha256-1.2.txt
    opencode                                    # then type /doc-sec

The order of the files does not matter, and the zips Azure gives work too. The
output should say `hash: matches ...` and `bundled Java: found`.

    docs/sec/README.md                 current report
    docs/sec/COMPONENTS.md             current list of libraries
    docs/sec/1.2/security_report.md    the report of version 1.2
    docs/sec/1.2/COMPONENTS.md         its list of libraries

Known vulnerabilities are only listed from a scan report you provide; the model
is told never to name one from memory. The document lists weak points: review it
before sharing it outside the company.

## small-steps (code changes, easy on the machine)

For changing code with a local model: plan first, then one small step per turn,
with the plan saved in `.small-steps/TASK.md` so any session can resume it.
It uses `docs/dev/README.md` and the module doc as a map instead of reading the code.

1. `/small-steps <what to change>` — reads the docs, writes the plan, waits.
2. Review `.small-steps/TASK.md`. To approve, run `/small-steps` (or say ok).
3. `/small-steps` again for each next step. New session? Same command: it resumes.
4. Finished tasks move to `.small-steps/done/`. Add `.small-steps/` to `.gitignore`.

There is no unattended loop for this on purpose: review each code step.

The generated docs are written in English. To change that, edit the
"Write the documentation in English" line in `opencode/agent/doc.md` and reinstall.

## Migrating a project from the old layout

Projects documented before `docs/dev/` existed have the docs loose in `docs/`.
`doc-migrate /path/to/repo --dry-run` shows what would move; run it without
`--dry-run` to move. Only the files listed in the old PLAN.md are moved.
