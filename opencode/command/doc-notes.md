---
description: Shrinks NOTES.md (dev docs; pass "manual" for the pre-manual)
agent: doc
---
Shrink the notes file. Folder: `docs/_doc/dev/` by default; if the argument
below is `manual`, use `docs/_doc/manual/` and `docs/manual/` instead.
Argument: $ARGUMENTS

Current size (lines, characters):
!`wc -lc docs/_doc/dev/NOTES.md docs/_doc/manual/NOTES.md 2>/dev/null`

NOTES.md is read in full by every session, so it must end under 60 lines and
under 4000 characters. Do this:

1. Copy NOTES.md to NOTES.md.bak in the same folder (only if no .bak exists yet).
2. For each item in NOTES.md, open its doc (`docs/dev/<target>.md`, or
   `docs/manual/<feature>.md`). Any bug, caveat or detail from NOTES.md that is
   missing there goes into that doc's "Caveats" section (or the matching
   section). Do not read source code for this.
3. Rewrite NOTES.md as: the title, then ONE line per item, at most 150 characters:
   `- <id>: <one-phrase summary> -> <doc path>`
   then a short "Project-wide" list (glossary terms, shared conventions), only
   what other items need.
4. Do not touch PLAN.md or STATE.md.

Finish by running `wc -lc` on NOTES.md, show the result and stop.
