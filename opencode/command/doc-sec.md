---
description: Writes or updates the security documentation (docs/sec/README.md)
agent: sec
---
Write the security documentation, following the "Cycle" from your instructions.

Component list (if missing, say that `doc-sec-collect` must be run first and stop):
!`head -9 docs/sec/COMPONENTS.md 2>/dev/null || echo MISSING`

Components per license:
!`grep '^| ' docs/sec/COMPONENTS.md 2>/dev/null | tail -n +2 | cut -d'|' -f5 | sort | uniq -c | sort -rn | head -30`

Pipeline, Ant build and installer files:
!`{ git ls-files --cached --others --exclude-standard 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '(pipeline[^/]*\.ya?ml|(^|/)\.?(azure|pipelines?|github/workflows)[^/]*/.*\.ya?ml|(^|/)(build[^/]*|ivy)\.xml|\.ns[ih])$' | head -40`

Jars and programs kept in the repository:
!`{ git ls-files 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '\.(jar|war|exe|dll|msi|so)$' | grep -vE '(^|/)target/' | head -60`

Extra input files:
!`ls -l docs/_doc/sec/input/ 2>/dev/null | tail -n +2`

SHA-256 files:
!`head -c 1500 docs/_doc/sec/input/*sha256* 2>/dev/null`

Current branch and version:
!`git log -1 --format='%h %ad %D' --date=short 2>/dev/null`

Sections still pending from an earlier session:
!`grep -B1 -n '^(pending)' docs/sec/README.md 2>/dev/null`

Extra instructions from the user for this session (may be empty):
$ARGUMENTS
Follow them as well, as long as they do not break your rules.
