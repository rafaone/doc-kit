---
description: Writes or updates the security documentation (docs/sec/README.md)
agent: sec
---
Write the security documentation, following the "Cycle" from your instructions.

Component list (if missing, say that `doc-sec-collect` must be run first and stop):
!`[ -f docs/sec/COMPONENTS.md ] && sed '/^|/,$d' docs/sec/COMPONENTS.md | tail -n +4 || echo MISSING`

Other programs and packages that ship:
!`grep '^- .*SHA-1 ' docs/sec/COMPONENTS.md 2>/dev/null | cut -d' ' -f2 | head -40`

Components per license:
!`grep '^| ' docs/sec/COMPONENTS.md 2>/dev/null | tail -n +2 | cut -d'|' -f5 | sort | uniq -c | sort -rn | head -30`

Pipeline files (YAML found by content, whatever the file name):
!`{ git ls-files --cached --others --exclude-standard 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '\.ya?ml$' | xargs -r -d '\n' grep -lE '^(trigger|pr|pool|stages|jobs|steps|on):' 2>/dev/null | head -20; ls docs/_doc/sec/input/*.y*ml 2>/dev/null`

Build and installer files:
!`{ git ls-files --cached --others --exclude-standard 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '((^|/)(pom|build[^/]*|ivy)\.xml|\.ns[ih]|\.sh)$' | head -40`

Bundled Java, from the `release` file of the installed product:
!`grep -E '^(JAVA_|IMPLEMENTOR|OS_ARCH)' docs/_doc/sec/input/release 2>/dev/null | head -8`

Facts read from the finished installer:
!`head -c 5000 docs/_doc/sec/input/installer.txt 2>/dev/null`

Facts picked from the pipeline logs (more in docs/_doc/sec/input/log-facts.txt and logs/):
!`head -c 9000 docs/_doc/sec/input/log-facts.txt 2>/dev/null`

Jars and programs kept in the repository:
!`{ git ls-files 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '\.(jar|war|exe|dll|msi|so|deb|rpm|tgz|tar\.gz)$' | grep -vE '(^|/)target/' | head -60`

Data and key files kept in the repository (never open the key files):
!`{ git ls-files 2>/dev/null || find . -type f -not -path './.git/*' | sed 's|^\./||'; } | grep -iE '\.(db|sqlite3?|mdb|accdb|jks|keystore|p12|pfx|pem|key)$' | head -30`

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
