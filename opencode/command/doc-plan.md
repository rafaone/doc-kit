---
description: Creates the repository's documentation plan (checklist)
agent: doc
---
Create the `docs/_doc/dev/` folder and the files `PLAN.md`, `STATE.md` and `NOTES.md`.

To build the plan, do NOT read file contents. Use only the structure
(line count and path of every source file, any language):
!`{ git ls-files --cached --others --exclude-standard 2>/dev/null || find . -type f -not -path './.git/*'; } | grep -vE '^(\./)?(docs|node_modules|vendor|build|dist|out|target|\.venv|\.small-steps)/' | grep -viE '\.(png|jpe?g|gif|bmp|ico|svg|pdf|zip|gz|7z|rar|tar|bin|exe|dll|so|o|a|lib|obj|hex|elf|map|lock|woff2?|ttf|mp[34]|wav)$' | head -3000 | xargs -r -d '\n' wc -l 2>/dev/null | sort -k2 | tail -400`

If the list above is empty, run `ls -R` (names only) to see the structure instead.

PLAN.md rules:
- Include an item for `docs/dev/README.md` (overview and index of all module docs), placed LAST in the list.
- One item per folder/module with up to ~10 files and ~3000 lines; split larger ones.
- Format of each item:

```
- [ ] <id> <folder or files> -> docs/dev/<target>.md
  - [ ] read
  - [ ] draft
  - [ ] complete
  - [ ] review
```

STATE.md starts with the line `idle`. NOTES.md starts empty with the title `# Global notes`.
Extra focus (optional): $ARGUMENTS
Save the three files and stop.
