#!/usr/bin/env bash
# light-check.sh: a secret scan of the pull request's commits, and a syntax check of every shell, Python,
# JSON, YAML and plist file in the repo (CLAUD-1163).
#
# Reads BASE and HEAD, the pull request's two commit ids. Everything that can loosen this check lives
# under .github/, which only the repo's owner may change:
#   .github/.gitleaksignore    fingerprints of false alarms, one per line (gitleaks prints them)
#   .github/light-check-skip   files that are broken on purpose, one shell pattern per line
# LIGHT_CHECK_GITLEAKS names an installed gitleaks (for a run on your own machine).
set -euo pipefail
VERSION="8.30.1"
SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb" # its linux_x64 file, from the release's checksums
cd "$(dirname "${BASH_SOURCE[0]}")/.."
die() { printf 'light check failed: %s\n' "$*" >&2; exit 1; }
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

for id in "${BASE:-}" "${HEAD:-}"; do
  [[ "$id" =~ ^[0-9a-f]{40}$ ]] || die "BASE and HEAD must be full commit ids"
  git cat-file -e "${id}^{commit}" 2>/dev/null || die "commit ${id} is not in this checkout"
done
[ -z "$(git rev-list --min-parents=3 --max-count=1 "${BASE}..${HEAD}")" ] || die "a commit merges more than two branches at once; its changes cannot be shown"

scanner="${LIGHT_CHECK_GITLEAKS:-}"
if [ -z "$scanner" ]; then
  curl -fsSL --retry 3 -o "$TMP/gitleaks.tar.gz" \
    "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_linux_x64.tar.gz" || die "gitleaks was not downloaded"
  printf '%s  %s\n' "$SHA256" "$TMP/gitleaks.tar.gz" | sha256sum -c - >/dev/null || die "gitleaks does not match its checksum"
  tar -xzf "$TMP/gitleaks.tar.gz" -C "$TMP" gitleaks
  scanner="$TMP/gitleaks"
fi

echo "Secrets in this pull request's commits"
unset GITLEAKS_CONFIG GITLEAKS_CONFIG_TOML
printf '[extend]\nuseDefault = true\n' >"$TMP/gitleaks.toml"
mkdir "$TMP/no-ignores"
ignores="$TMP/no-ignores"; [ ! -f .github/.gitleaksignore ] || ignores=".github"
# A mirror without a working tree: the repo's own .gitleaksignore and .gitleaks.toml are not looked at.
git clone --quiet --bare . "$TMP/repo.git"
git -C "$TMP/repo.git" fetch --quiet "$PWD" "$HEAD" "$BASE"
rc=0
# remerge: of a merge, show what its author wrote into it, and not what the other branch already had
"$scanner" git --redact --no-banner --no-color --verbose --config "$TMP/gitleaks.toml" --gitleaks-ignore-path "$ignores" \
  --ignore-gitleaks-allow --log-opts="--diff-merges=remerge ${BASE}..${HEAD}" "$TMP/repo.git" >"$TMP/found" 2>"$TMP/messages" || rc=$?
# gitleaks can exit 0 when its scan failed, so its messages count too. A range without changes reads 0 commits.
if grep -qE '(^| )(ERR|FTL) ' "$TMP/messages" || ! grep -q 'commits scanned' "$TMP/messages"; then die "the secret scan did not run"; fi
if [ "$rc" != "0" ]; then
  grep -E '^(RuleID|File|Line|Fingerprint):' "$TMP/found" | LC_ALL=C tr -cd '[:print:]\n' | sed 's/^/  /'
  die "a commit holds what looks like a secret; take it out of the history of this branch and revoke it"
fi
echo "  none"

echo "Syntax"
cat >"$TMP/syntax.py" <<'PY'
import ast, fnmatch, json, pathlib, plistlib, re, subprocess, sys

COMMENTS_OK = ("tsconfig*.json", "jsconfig*.json", ".eslintrc.json", "devcontainer.json", "*/.vscode/*.json", ".vscode/*.json")
RUBY = 'require "yaml"; YAML.parse_stream(File.read(ARGV[0], encoding: "bom|utf-8"), filename: "file")'


def run(*argv):
    done = subprocess.run(argv, capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise ValueError((done.stderr.strip().splitlines() or ["not valid"])[-1])


def shebang(path):
    with open(path, "rb") as fh:
        first = fh.readline(200)
    found = re.match(rb"#!\s*(?:\S*/env\s+(?:-S\s+)?)?(?:\S*/)?([a-z]+)", first)
    return found.group(1).decode() if found else ""


def kind(path):
    suffix = path.suffix.lower()
    if suffix in (".py", ".json", ".plist"):
        return suffix[1:]
    if suffix in (".yml", ".yaml"):
        return "yaml"
    if not suffix and shebang(path) == "python":
        return "py"
    return "shell" if shebang(path) in ("bash", "sh") or (suffix in (".sh", ".bash") and not shebang(path)) else ""


def check(path, what):
    if what == "py":
        ast.parse(path.read_bytes())
    elif what == "json":
        try:
            json.loads(path.read_text("utf-8-sig"))
        except ValueError:
            if not any(fnmatch.fnmatch(str(path), p) or fnmatch.fnmatch(path.name, p) for p in COMMENTS_OK):
                raise
    elif what == "plist":
        plistlib.loads(path.read_bytes())
    elif what == "yaml":
        run("ruby", "-e", RUBY, "./" + str(path))  # a file name must never look like an option
    else:
        run("bash", "-n", "./" + str(path))


skip_file = pathlib.Path(".github/light-check-skip")
skip = [s for s in (skip_file.read_text().splitlines() if skip_file.is_file() else []) if s.strip() and not s.startswith("#")]
listed = subprocess.run(["git", "ls-files", "-s", "-z"], check=True, capture_output=True).stdout.split(b"\0")
counts, broken = {}, 0
for row in filter(None, listed):
    meta, name = row.split(b"\t", 1)
    name = name.decode("utf-8", "surrogateescape")
    if not meta.startswith(b"100") or any(fnmatch.fnmatch(name, s.strip()) for s in skip):
        continue
    path = pathlib.Path(name)
    what = kind(path)
    if not what:
        continue
    counts[what] = counts.get(what, 0) + 1
    try:
        check(path, what)
    except Exception as exc:  # any reason the file cannot be read as what it says it is
        broken += 1
        print(f"  broken: {name!r} ({type(exc).__name__}: {ascii(str(exc))[:200]})")
print("  checked: " + (", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "no files of these kinds"))
sys.exit(1 if broken else 0)
PY
python3 -I "$TMP/syntax.py" || die "files with broken syntax, listed above"
echo "light check passed"
