#!/usr/bin/env python3
"""Collects the facts /doc-sec needs. Run it before /doc-sec, once per release.

Usage: doc-sec-collect [repo] [file ...]
  repo    repository folder (default: current folder). With a root pom.xml the
          list comes from Maven; without one (Ant, legacy) from the .jar files
          in the folder, reading what each jar says about itself
  file    optional extras, copied to docs/_doc/sec/input/: the .sha256 of the
          installer, the `release` file of the Java folder of the installed
          product (it states the exact Java version), the pipeline YAML when
          it is not in the repository, a pipeline log, a vulnerability scan report

Writes:
  docs/sec/COMPONENTS.md        table of libraries, versions and licenses
  docs/_doc/sec/input/bom.json  the same list as a CycloneDX SBOM (Maven only)
The input folder is ignored by git: logs may contain secrets.

Maven downloads the CycloneDX plugin the first time (needs internet or a
filled ~/.m2). Nothing from the project is uploaded.
Env: MVN (default: ./mvnw if present, else mvn), CYCLONEDX_VERSION (default 2.9.1)
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

if any(a in ("-h", "--help") for a in sys.argv[1:]):
    sys.exit(print(__doc__))

args = sys.argv[1:]
repo = Path(args[0] if args else ".").resolve()
extras = [Path(a).resolve() for a in args[1:]]
if not repo.is_dir():
    sys.exit(f"{repo} is not a folder: the first argument is the repository")
for f in extras:
    if not f.is_file():
        sys.exit(f"file not found: {f}")

inp = repo / "docs/_doc/sec/input"
inp.mkdir(parents=True, exist_ok=True)
(inp / ".gitignore").write_text("*\n")
for f in extras:
    if f.parent != inp:
        shutil.copy(f, inp / f.name)
        print(f"copied {f.name}")

out = repo / "docs/sec/COMPONENTS.md"


def cell(text):
    return " ".join(str(text or "").split()).replace("|", "/")


# --- no Maven: read the jars -------------------------------------------------
SKIP = {".git", "node_modules", "target", "build", "dist", "out", "bin", "docs"}


def jar_facts(path):
    """(group, name, version, license, where the version came from), only from the jar itself."""
    group = version = lic = source = ""
    m = re.match(r"(.+?)[-_.]v?(\d[\w.\-]*)$", path.stem)
    name = m.group(1) if m else path.stem
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            mf = {}
            entry = next((n for n in names if n.upper() == "META-INF/MANIFEST.MF"), None)
            if entry:
                text = re.sub(r"\r?\n ", "", z.read(entry).decode("utf-8", "replace"))
                for line in text.splitlines():
                    if not line.strip():
                        break                       # only the main section
                    k, _, v = line.partition(":")
                    mf.setdefault(k.strip().lower(), v.strip())
            props = [n for n in names if re.fullmatch(r"META-INF/maven/.+/pom\.properties", n)]
            if len(props) == 1:                     # several = libraries repackaged inside
                kv = dict(l.split("=", 1) for l in z.read(props[0]).decode("utf-8", "replace").splitlines() if "=" in l)
                group, name = kv.get("groupId", "").strip(), kv.get("artifactId", name).strip()
                version, source = kv.get("version", "").strip(), "pom.properties"
                pom = props[0].replace("pom.properties", "pom.xml")
                if pom in names:
                    try:
                        root = ET.fromstring(z.read(pom))
                        lic = " / ".join(e.text.strip() for e in root.findall("./{*}licenses/{*}license/{*}name") if e.text)
                    except ET.ParseError:
                        pass
            for key in ("implementation-version", "bundle-version", "specification-version"):
                if not version and mf.get(key):
                    version, source = mf[key], f"manifest {key}"
            lic = lic or mf.get("bundle-license", "")
            if not lic and any(re.search(r"(^|/)(LICENSE|LICENCE|COPYING)[^/]*$", n, re.I) for n in names):
                lic = "**see license file in the jar**"
            if len(props) > 1:
                source = f"{source or 'none'}; contains {len(props)} libraries"
    except (zipfile.BadZipFile, OSError):
        source = "unreadable jar"
    if not version and m:
        version, source = m.group(2), "file name"
    return group, name, version or "**unknown**", lic or "**not declared**", source or "none"


def from_jars():
    found = {}
    for folder, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for f in sorted(files):
            if f.lower().endswith(".jar"):
                p = Path(folder) / f
                found.setdefault(hashlib.sha1(p.read_bytes()).hexdigest(), []).append(p)
    if not found:
        sys.exit(f"no pom.xml and no .jar files in {repo} (folders skipped: {', '.join(sorted(SKIP))})")
    rows = sorted([*map(cell, jar_facts(ps[0])), cell(", ".join(str(p.relative_to(repo)) for p in ps)), sha]
                  for sha, ps in found.items())
    unknown = sum("unknown" in r[2] for r in rows)
    missing = sum("not declared" in r[3] for r in rows)
    lines = ["# Third-party components", "",
             "Generated by `doc-sec-collect` from the .jar files (no Maven). Do not edit: run it again instead.", "",
             f"- Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
             f"- Components: {len(rows)} jars found in the repository (it may include build and test tools, and our own jars)",
             f"- Without a declared license: {missing}; without a known version: {unknown}",
             f"- Folders skipped: {', '.join(sorted(SKIP))}", "",
             "| Group | Component | Version | License | Version read from | File | SHA-1 |", "|---|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (inp / "bom.json").unlink(missing_ok=True)      # a list from another kind of run would mislead
    print(f"{out.relative_to(repo)}: {len(rows)} jars, {missing} without a declared license, {unknown} without a known version")
    print("next: /doc-sec in opencode")


if not (repo / "pom.xml").is_file():
    print("no root pom.xml: reading the .jar files")
    from_jars()
    sys.exit()

# --- Maven -------------------------------------------------------------------
mvn = os.environ.get("MVN") or ("./mvnw" if os.access(repo / "mvnw", os.X_OK) else "mvn")
version = os.environ.get("CYCLONEDX_VERSION", "2.9.1")
made = repo / "target/bom.json"
made.unlink(missing_ok=True)      # never report the list of an earlier run
cmd = [mvn, "-B", "-q", f"org.cyclonedx:cyclonedx-maven-plugin:{version}:makeAggregateBom",
       "-DoutputFormat=json", "-DoutputName=bom", "-Dcyclonedx.skipAttach=true"]
print("running:", " ".join(cmd))
try:
    code = subprocess.run(cmd, cwd=repo).returncode
except OSError as e:
    sys.exit(f"could not run {mvn}: {e}")
if code or not made.is_file():
    sys.exit("Maven did not produce target/bom.json (see the messages above). COMPONENTS.md was not changed.")
shutil.copy(made, inp / "bom.json")
bom = json.loads(made.read_text(encoding="utf-8"))


def licenses(c):
    names = []
    for entry in c.get("licenses") or []:
        lic = entry.get("license") or {}
        names.append(entry.get("expression") or lic.get("id") or lic.get("name") or "")
    return " / ".join(n for n in names if n) or "**not declared**"


# modules of this same build are listed by Maven as components: they are not third party
own = set()
for pom in repo.rglob("pom.xml"):
    if "target" not in pom.relative_to(repo).parts:
        try:
            root = ET.parse(pom).getroot()
            ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
            group = root.findtext(f"{ns}groupId") or root.findtext(f"{ns}parent/{ns}groupId") or ""
            own.add((group.strip(), (root.findtext(f"{ns}artifactId") or "").strip()))
        except ET.ParseError:
            pass

rows = sorted({(cell(c.get("group")), cell(c.get("name")), cell(c.get("version")), cell(licenses(c)),
                "optional" if c.get("scope") == "optional" else "")
               for c in bom.get("components") or []
               if (c.get("group") or "", c.get("name")) not in own})
missing = sum(1 for r in rows if "not declared" in r[3])
main = (bom.get("metadata") or {}).get("component") or {}

out.parent.mkdir(parents=True, exist_ok=True)
lines = ["# Third-party components", "",
         "Generated by `doc-sec-collect` from Maven. Do not edit: run it again instead.", "",
         f"- Product: {main.get('name', '?')} {main.get('version', '?')}",
         f"- Generated: {(bom.get('metadata') or {}).get('timestamp', '?')}",
         f"- Components: {len(rows)} (direct and transitive, test-only ones excluded)",
         f"- Without a declared license: {missing}", "",
         "| Group | Component | Version | License | Note |", "|---|---|---|---|---|"]
lines += ["| " + " | ".join(r) + " |" for r in rows]
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"{out.relative_to(repo)}: {len(rows)} components, {missing} without a declared license")
print("next: /doc-sec in opencode")
