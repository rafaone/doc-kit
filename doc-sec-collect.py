#!/usr/bin/env python3
"""Collects the facts /doc-sec needs. Run it before /doc-sec, once per release.

Usage: doc-sec-collect [repo] [file ...]
  repo    repository folder (default: current folder). With a root pom.xml the
          list comes from Maven; without one (Ant, legacy) from the .jar files
          in the folder, reading what each jar says about itself
  file    optional extras, in any order:
          - the installer .exe, as is or in the zip Azure gives for an artifact.
            It is opened with 7z, never run or installed: gives its SHA-256,
            whether it is signed, the files it ships and the exact Java version
          - the pipeline logs: the zip of "Download logs" in Azure, or .txt/.log
          - the .sha256 (or .txt) of the installer; it is compared with the .exe
          - the pipeline YAML when it is not in the repository, a vulnerability
            scan report, the `release` file of the bundled Java

Projects without Maven also take, among the extras, what ships to the customer:
the finished package (.tar.gz, .tgz, .tar, .zip) or a folder, such as the
frozen JDK. They are read in place, including archives inside archives, and
not copied. This finds libraries that are not in the repository, for example
the ones added to the lib/ext folder of the Java, and says which jars ship.

Writes:
  docs/sec/COMPONENTS.md        table of libraries, versions and licenses
  docs/_doc/sec/input/bom.json  the same list as a CycloneDX SBOM (Maven only)
  docs/_doc/sec/input/installer.txt  facts read from the .exe
  docs/_doc/sec/input/log-facts.txt  the useful lines of the logs (in input/logs/)
The input folder is ignored by git: logs may contain secrets.

Maven downloads the CycloneDX plugin the first time (needs internet or a
filled ~/.m2). Nothing from the project is uploaded.
Env: MVN (default: ./mvnw if present, else mvn), CYCLONEDX_VERSION (default 2.9.1)
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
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
    if not f.exists():
        sys.exit(f"not found: {f}")
ARCHIVES = (".tar.gz", ".tgz", ".tar", ".zip")
tmp = tempfile.TemporaryDirectory(prefix="doc-sec-")
PLAIN = (".exe", ".txt", ".log", ".yml", ".yaml", ".sha256")


def unwrap(f):
    """Files of a zip downloaded from Azure (logs or an artifact); None when it is something else."""
    if not f.name.lower().endswith(".zip"):
        return None
    try:
        with zipfile.ZipFile(f) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            if not names or not all(n.lower().endswith(PLAIN) for n in names):
                return None
            folder = Path(tempfile.mkdtemp(dir=tmp.name))
            found = []
            for n in names:                         # flat names: "Job/3_Build.txt" -> "Job__3_Build.txt"
                target = folder / re.sub(r"[/\\]+", "__", n).lstrip(".")
                if n.lower().endswith(".exe") or "sha256" in n.lower():
                    target = folder / re.split(r"[/\\]", n)[-1]
                target.write_bytes(z.read(n))
                found.append(target)
            return found
    except zipfile.BadZipFile:
        sys.exit(f"{f.name} is not a valid zip, download it again")


extras = [g for f in extras for g in (unwrap(f) or [f])]
packages = [f for f in extras if f.is_dir() or f.name.lower().endswith(ARCHIVES)]
extras = [f for f in extras if f not in packages]

inp = repo / "docs/_doc/sec/input"
inp.mkdir(parents=True, exist_ok=True)
(inp / ".gitignore").write_text("*\n")


def text_of(f):
    data = f.read_bytes()
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")


def is_hash(f):
    return "sha256" in f.name.lower() or (f.stat().st_size < 1000 and re.search(r"\b[0-9a-fA-F]{64}\b", text_of(f)))


installers = [f for f in extras if f.suffix.lower() == ".exe"]
hashes = [f for f in extras if f.suffix.lower() in (".txt", ".sha256") and is_hash(f)]
logs = [f for f in extras if f.suffix.lower() in (".txt", ".log") and f not in hashes
        and not re.search(r"scan|trivy|grype|vuln|report", f.name, re.I)]
for f in extras:
    if f not in installers and f not in logs and f.parent != inp:
        shutil.copy(f, inp / f.name)
        print(f"copied {f.name}")

# --- pipeline logs -----------------------------------------------------------
FACTS = {
    "What was built": r"^HEAD is now at|Starting: Checkout|^Command line defined|^Output: |^\[INFO\] Building |BUILD (SUCCESS|FAILURE)|"
                      r"Tests run: \d+, Failures: \d+, Errors: \d+, Skipped: \d+$|^Associated artifact|in the shaded jar",
    "Dependency or vulnerability scan": r"Dependency.Scanning (tool )?(v\S+ )?has|Submitted \d+ registrations|Total +│|"
                      r"vulnerability processing status|View alerts|/alerts\?|\b(trivy|grype|snyk|owasp dependency)",
    "SQL that writes login, user or key data": r"\binsert\s+into\s+\S*(login|user|passw|cred|key|token)",
    "Tools and versions": r"(java|openjdk) version|runtime environment|java_home|apache maven \d|apache ant|makensis v|"
                          r"nsis.{0,20}\d\.\d|^\s*(image|version|runner image|operating system):",
    "Downloads": r"https?://|\bsaved \[",
    "Signing and hashes": r"signtool|jarsigner|authenticode|code ?sign|sha-?256",
    "Other steps": r"^(Use preinstalled|Downloading (?!task|from)|JRE installed)",
    "Warnings and errors": r"##\[(warning|error)\]|^\s*\[?(warning|error)\b",
}

# lines of the Azure task headers, git and tool banners that only look like facts
NOISE = re.compile(r"^(Help|Description|Author|Task|Version) {2,}:|^##\[command\]|^From https?://|^ *\((JAVA|JRE)_HOME|"
                   r"^(java version:|remote:)|Starting: Print|Finishing:|Included Software|Image Release|"
                   r"^\[WARNING\]\s*(\^|\*|@|- META-INF|$)|is being set to")


def clean(line):
    line = re.sub(r"\x1b\[[0-9;]*m", "", line)
    line = re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?", "", line)       # Azure time stamp
    line = re.sub(r"(https?://)[^/\s@]+@", r"\1***@", line)             # user in the address
    line = re.sub(r"(https?://[^\s?\"']+)\?[^\s\"']*", r"\1?...", line)  # signed addresses
    line = re.sub(r"(?i)((?:password|passwd|pwd|secret|token|api[-_]?key|storepass|keypass)\w*[\"']?\s*[=:]\s*|-(?:storepass|keypass)\s+)\S+", r"\1***", line)
    line = re.sub(r"(?i)(authorization:\s*|bearer\s+|basic\s+(?=[\w+/=]{16})).*", r"\1***", line)
    line = re.sub(r"(?i)(\binsert\s+into\b.*?\bvalues\b).*", r"\1 (***)", line)
    return line.strip()[:300]


def read_logs():
    folder = inp / "logs"
    texts = [(f.name, text_of(f)) for f in logs]    # read first: they may be the ones already there
    shutil.rmtree(folder, ignore_errors=True)       # never mix the logs of two releases
    folder.mkdir()
    for name, text in texts:
        (folder / name).write_text(text, encoding="utf-8")
    seen, repos, asked, facts = set(), {}, {}, {k: [] for k in FACTS}
    # files of one step ("Job__3_Build.txt") first: they tell the step, the log of the whole job repeats them
    for name, text in sorted(texts, key=lambda t: ("__" not in t[0], t[0])):
        step = name
        for line in map(clean, text.splitlines()):
            if line.startswith("##[section]Starting: "):
                step = line.split(": ", 1)[1]
            if NOISE.search(line):
                continue
            m = re.search(r"Download(ing|ed) from (\S+): ((https?://[^/\s]+)\S*)", line)
            if m:
                (repos if m[1] == "ed" else asked).setdefault((m[2], m[4]), set()).add(m[3])
                continue
            kind = next((k for k, rx in FACTS.items() if re.search(rx, line, re.I)), None)
            if kind and line not in seen:
                seen.add(line)
                facts[kind].append(f"{step}: {line}")
    lines = [f"Lines picked from {len(texts)} log files in docs/_doc/sec/input/logs/ (grep there for the rest)"]
    if repos or asked:
        lines += ["", "## Maven repositories (0 served = asked first or as a fallback, had nothing)"]
        lines += [f"{k[0]} {k[1]}: asked for {len(asked.get(k, repos.get(k, ())))} files, served {len(repos.get(k, ()))}"
                  for k in sorted(repos.keys() | asked.keys())]
    shaded = [f for f in facts["What was built"] if "in the shaded jar" in f]
    if shaded:
        facts["What was built"] = [f for f in facts["What was built"] if f not in shaded]
        names = sorted({f.split("Including ")[1].split(" in the")[0] for f in shaded})
        lines += ["", f"## Libraries packed inside the product jar ({len(names)})", *names]
    for kind, found in facts.items():
        lines += ["", f"## {kind} ({len(found)})", *found[:25]]
        if len(found) > 25:
            lines.append(f"... {len(found) - 25} more, use grep")
    (inp / "log-facts.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"logs: {len(texts)} files, {sum(map(len, facts.values()))} useful lines in log-facts.txt")


# --- installer ---------------------------------------------------------------
def is_signed(data):
    """True when the .exe carries an Authenticode signature (it does not say that it is valid)."""
    try:
        opt = int.from_bytes(data[60:64], "little") + 24
        if data[opt - 24:opt - 20] != b"PE\0\0":
            return None
        table = opt + (112 if data[opt:opt + 2] == b"\x0b\x02" else 96) + 4 * 8
        return int.from_bytes(data[table + 4:table + 8], "little") > 0
    except IndexError:
        return None


def read_installers():
    tool = next((t for t in ("7z", "7zz", "7za") if shutil.which(t)), None)
    expected = {h.lower(): f.name for f in hashes for h in re.findall(r"\b[0-9a-fA-F]{64}\b", text_of(f))}
    lines = []
    (inp / "release").unlink(missing_ok=True) if not any(f.name == "release" for f in extras) else None
    for exe in installers:
        data = exe.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        signed = {True: "yes, a signature is present (validity not checked)", False: "NO", None: "unknown"}[is_signed(data)]
        match = "no hash file given" if not expected else f"matches {expected[sha]}" if sha in expected else "DOES NOT MATCH the hash file given"
        lines += [f"# {exe.name}", f"Size: {len(data)} bytes", f"SHA-256: {sha}", f"Published hash: {match}", f"Signed: {signed}"]
        print(f"{exe.name}: signed: {signed}; hash: {match}")
        if not tool:
            lines.append("Content: not read, 7z is not installed")
            print("WARNING: 7z not found (sudo apt install 7zip), the content of the installer was not read")
            continue
        folder = Path(tempfile.mkdtemp(dir=tmp.name)) / exe.stem
        listing = subprocess.run([tool, "l", "-slt", str(exe)], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL).stdout
        code = subprocess.run([tool, "x", "-y", f"-o{folder}", str(exe)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL).returncode
        files = sorted(f for f in folder.rglob("*") if f.is_file() and not f.is_symlink()) if folder.is_dir() else []
        kind = re.search(r"^SubType = (.+)$", listing, re.M) or re.search(r"^Type = (.+)$", listing, re.M)
        lines.append(f"Installer type, as 7z sees it: {kind.group(1) if kind else 'unknown'}")
        if code:
            lines.append("WARNING: 7z reported errors, the list below may be incomplete")
            print(f"WARNING: 7z could not read {exe.name} completely")
        javas = [f for f in files if f.name == "release" and "JAVA_VERSION" in text_of(f)]
        for f in javas:
            info = re.findall(r"^((?:JAVA_|IMPLEMENTOR|OS_ARCH)\w*=.*)$", text_of(f), re.M)
            lines.append(f"Bundled Java in {f.parent.relative_to(folder)}: {', '.join(info)}")
        if len(javas) == 1:
            shutil.copy(javas[0], inp / "release")
        in_java = [f.parent for f in javas]
        own = [f for f in files if not any(j in f.parents for j in in_java)]
        lines += [f"Files: {len(files)}, {len(own)} outside the Java folder:"]
        lines += [f"  {f.relative_to(folder)} ({f.stat().st_size} bytes)" for f in own[:150]]
        if len(own) > 150:
            lines.append(f"  ... {len(own) - 150} more")
        print(f"{exe.name}: {len(files)} files read, bundled Java: {'found' if javas else 'not found'}")
        if files:
            packages.append(folder)                 # projects without Maven: its jars are the ones that ship
    (inp / "installer.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if logs:
    read_logs()
if installers:
    read_installers()

out = repo / "docs/sec/COMPONENTS.md"


def cell(text):
    return " ".join(str(text or "").split()).replace("|", "/")


# --- no Maven: read the jars -------------------------------------------------
SKIP = {".git", "node_modules", "target", "build", "dist", "out", "bin", "docs"}


def jar_facts(path, data):
    """(group, name, version, license, where the version came from), only from the jar itself."""
    group = version = lic = source = ""
    inside = []                                     # libraries repackaged in this jar
    m = re.match(r"(.+?)[-_.]v?(\d[\w.\-]*)$", Path(path).stem)
    name = m.group(1) if m else Path(path).stem
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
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
            for n in props if len(props) > 1 else []:
                kv = dict(l.split("=", 1) for l in z.read(n).decode("utf-8", "replace").splitlines() if "=" in l)
                inside.append((kv.get("groupId", "").strip(), kv.get("artifactId", "?").strip(), kv.get("version", "?").strip()))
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
    return group, name, version or "**unknown**", lic or "**not declared**", source or "none", inside


# jars that belong to Java 8 itself; anything else in its folders was added by someone
JAVA_JARS = set("""rt jce jsse charsets resources jfr management-agent plugin deploy javaws jfxswt ant-javafx
    cldrdata dnsns jaccess jfxrt localedata nashorn sunec sunjce_provider sunpkcs11 sunmscapi zipfs icedtea-sound
    access-bridge access-bridge-32 access-bridge-64 local_policy US_export_policy tools dt jconsole sa-jdi packager
    javafx-mx""".split())
OTHER = (".deb", ".rpm", ".so", ".dll", ".exe", ".msi", ".war")


def from_archive(label, data):
    """(path, content) of the interesting files of an archive, archives inside it included. Nothing is written to disk."""
    try:
        if label.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                items = [(n, (lambda n=n: z.read(n))) for n in z.namelist() if not n.endswith("/")]
                yield from pick(label, items)
        else:
            with tarfile.open(fileobj=io.BytesIO(data)) as t:
                items = [(m.name, (lambda m=m: t.extractfile(m).read())) for m in t.getmembers() if m.isfile()]
                yield from pick(label, items)
    except (tarfile.TarError, zipfile.BadZipFile, OSError, EOFError) as e:
        print(f"WARNING: could not read {label}: {e}")


def pick(label, items):
    for name, read in items:
        low = name.lower()
        full = f"{label}!/{name.removeprefix('./')}" if label else name
        if low.endswith(ARCHIVES):
            yield from from_archive(full, read())
        elif low.endswith((".jar", *OTHER)):
            yield full, read()


def from_folder(base, skip, archives):
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        rel = Path(folder).relative_to(base)
        yield from pick("", [(str(rel / f), Path(folder, f).read_bytes) for f in sorted(files)
                             if Path(folder, f).is_file() and (archives or not f.lower().endswith(ARCHIVES))])


def from_jars():
    jars, others, javas = {}, [], {}                # jars: sha1 -> [content, paths, ships]

    def add(found, ships):
        found = list(found)
        homes = {p[:-len("lib/rt.jar")]: d for p, d in found if p.endswith("lib/rt.jar")}
        for home, data in homes.items():
            javas[home or "./"] = jar_facts("rt.jar", data)[2]
        for path, data in found:
            stem, in_java = Path(path).stem, any(path.startswith(h) for h in homes)
            if path.lower().endswith(".jar"):
                if stem in JAVA_JARS and (in_java or any(path.startswith(re.sub(r"jre/$", "", h)) for h in homes)):
                    continue
                item = jars.setdefault(hashlib.sha1(data).hexdigest(), [data, [], False])
                item[1].append(path)
                item[2] = item[2] or ships
            elif ships and not in_java:
                others.append((path, hashlib.sha1(data).hexdigest()))

    add(from_folder(repo, SKIP, False), False)
    for pkg in packages:
        print(f"reading {pkg.name}")
        if pkg.is_dir():
            add(((f"{pkg.name}/{p}", d) for p, d in from_folder(pkg, {".git"}, True)), True)
        else:
            add(from_archive(pkg.name, pkg.read_bytes()), True)
    if not jars:
        sys.exit("no pom.xml and no .jar files found. If the libraries are not in the repository, pass the finished "
                 "package or the folder of the JDK:\n  doc-sec-collect . package.tar.gz")
    rows = []
    for sha, (data, paths, ships) in jars.items():
        *facts, inside = jar_facts(paths[0], data)
        where, ship = cell(", ".join(paths)), ("yes" if ships else "not in the package") if packages else "?"
        rows.append([*map(cell, facts), ship, where, sha])
        rows += [[cell(g), cell(n), cell(v), "**not declared**", "inside another jar", ship, where, ""] for g, n, v in inside]
    rows.sort()
    unknown = sum("unknown" in r[2] for r in rows)
    missing = sum("not declared" in r[3] for r in rows)
    lines = ["# Third-party components", "",
             "Generated by `doc-sec-collect` from the .jar files (no Maven). Do not edit: run it again instead.", "",
             f"- Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
             f"- Read: the repository{''.join(', ' + p.name for p in packages)}",
             f"- Components: {len(rows)} (it may include our own jars, and build and test tools)",
             f"- Without a declared license: {missing}; without a known version: {unknown}",
             f"- Repository folders skipped: {', '.join(sorted(SKIP))}"]
    lines += [f"- Java found: {v} in `{h}`" for h, v in sorted(javas.items())]
    lines += ["", "| Group | Component | Version | License | Version read from | Ships | File | SHA-1 |",
              "|---|---|---|---|---|---|---|---|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    if others:
        lines += ["", "## Other programs and packages that ship", ""]
        lines += [f"- `{p}` (SHA-1 {h})" for p, h in sorted(set(others))]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (inp / "bom.json").unlink(missing_ok=True)      # a list from another kind of run would mislead
    print(f"{out.relative_to(repo)}: {len(rows)} components, {missing} without a declared license, {unknown} without a known version")
    print("next: /doc-sec in opencode")


if not (repo / "pom.xml").is_file():
    print("no root pom.xml: reading the .jar files")
    from_jars()
    sys.exit()
if any(tmp.name not in str(p) for p in packages):
    print("Maven project: packages and folders are ignored, the list comes from Maven")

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
