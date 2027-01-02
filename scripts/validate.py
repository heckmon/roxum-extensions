#!/usr/bin/env python3
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile

HEAD = "head"
BASE_SHA = os.environ["BASE_SHA"]
HEAD_SHA = os.environ["HEAD_SHA"]
PR_AUTHOR = os.environ["PR_AUTHOR"].lower()

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")
PATH_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(\.git)?$", re.I)
FILE_RE = re.compile(r"^extensions/([a-z0-9][a-z0-9-]{2,39})\.json$")
CATEGORY_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
ICON_SUFFIXES = (".svg", ".png")
RESERVED = {"roxum", "core", "official", "builtin"}
ALLOWED_KEYS = {"repo", "commit", "path"}

errors = []


def git(*args, cwd=HEAD):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


def show(rev, path):
    try:
        return git("show", f"{rev}:{path}")
    except subprocess.CalledProcessError:
        return None


def load_json(raw):
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def owner_of(repo_url):
    match = REPO_RE.match(repo_url) if isinstance(repo_url, str) else None
    return match.group(1).lower() if match else None


def valid_path(path):
    if path == "":
        return True
    if not isinstance(path, str):
        return False
    parts = path.split("/")
    return PATH_RE.match(path) is not None and ".." not in parts and "" not in parts


def package_file(path):
    return f"{path}/package.json" if path else "package.json"


def parse_version(value):
    match = SEMVER_RE.match(str(value))
    return tuple(int(part) for part in match.groups()) if match else None


def fetch_commit(repo_url, sha):
    """Fetch one commit into a fresh repository. Returns its directory, or None."""
    checkout = tempfile.mkdtemp()
    git("init", "-q", cwd=checkout)
    try:
        git("fetch", "-q", "--depth", "1", repo_url, sha, cwd=checkout)
    except subprocess.CalledProcessError:
        return None
    return checkout


def read_at(checkout, path):
    try:
        return git("show", f"FETCH_HEAD:{path}", cwd=checkout)
    except subprocess.CalledProcessError:
        return None


def file_exists(checkout, path):
    return subprocess.run(["git", "cat-file", "-e", f"FETCH_HEAD:{path}"],
                          cwd=checkout, capture_output=True).returncode == 0


def check_package(repo_url, sha, path, name):
    """Checks that need the pinned commit. Returns the parsed package.json or None."""
    checkout = fetch_commit(repo_url, sha)
    if checkout is None:
        errors.append(f"'{name}': cannot fetch commit {sha[:8]} from {repo_url}")
        return None

    pkg_file = package_file(path)
    pkg = load_json(read_at(checkout, pkg_file))
    if not isinstance(pkg, dict):
        errors.append(f"'{name}': {pkg_file} missing or invalid at {sha[:8]}")
        return None

    if pkg.get("name") != name:
        errors.append(f"'{name}': {pkg_file} name is '{pkg.get('name')}', expected '{name}'")
    if not str(pkg.get("description", "")).strip():
        errors.append(f"'{name}': {pkg_file} needs a description")
    if str(pkg.get("publisher", "")).lower() != PR_AUTHOR:
        errors.append(f"'{name}': publisher must be '{PR_AUTHOR}', found '{pkg.get('publisher')}'")
    if parse_version(pkg.get("version")) is None:
        errors.append(f"'{name}': version must be MAJOR.MINOR.PATCH, found '{pkg.get('version')}'")

    roxum = pkg.get("roxum")
    if isinstance(roxum, dict) and "category" in roxum:
        category = roxum["category"]
        if not isinstance(category, str) or not CATEGORY_RE.match(category):
            errors.append(f"'{name}': roxum.category must be lowercase letters, digits and hyphens")

    if "icon" in pkg:
        icon = pkg["icon"]
        if (not isinstance(icon, str) or not icon.lower().endswith(ICON_SUFFIXES)
                or posixpath.isabs(icon) or ".." in icon.split("/")):
            errors.append(f"'{name}': icon must be a relative .svg or .png path")
        else:
            icon_file = posixpath.normpath(f"{path}/{icon}" if path else icon)
            if not file_exists(checkout, icon_file):
                errors.append(f"'{name}': icon file {icon_file} is missing at {sha[:8]}")

    repo_match = REPO_RE.match(repo_url)
    if not path and repo_match and repo_match.group(2).lower() != name:
        errors.append(f"'{name}': repo must be named '{name}' when no path is given")

    return pkg


def past_releases(name):
    """(repo, path, commit) for every version of extensions/<name>.json on main."""
    rel = f"extensions/{name}.json"
    releases = []
    for commit in git("log", "--format=%H", BASE_SHA, "--", rel).split():
        data = load_json(show(commit, rel))
        if isinstance(data, dict) and data.get("repo") and data.get("commit"):
            releases.append((data["repo"], data.get("path", ""), data["commit"]))
    return releases


def check_version(name, pkg, entry, base_entry):
    current = parse_version(pkg.get("version"))
    if current is None:
        return

    if base_entry is not None and base_entry.get("commit") == entry["commit"]:
        return

    previous = []
    for repo, path, commit in past_releases(name):
        checkout = fetch_commit(repo, commit)
        if checkout is None:
            continue  # commit no longer exists; cannot be used to block a release
        old_pkg = load_json(read_at(checkout, package_file(path)))
        if isinstance(old_pkg, dict):
            parsed = parse_version(old_pkg.get("version"))
            if parsed is not None:
                previous.append((parsed, old_pkg["version"]))

    if previous:
        highest, highest_text = max(previous)
        if current <= highest:
            errors.append(
                f"'{name}': version {pkg.get('version')} must be higher than the previous "
                f"release {highest_text}; bump the version in package.json"
            )


def entries_at(rev):
    """Valid-JSON extension entries at a revision, keyed by file path."""
    result = {}
    for path in git("ls-tree", "--name-only", rev, "extensions/").splitlines():
        if FILE_RE.match(path):
            entry = load_json(show(rev, path))
            if isinstance(entry, dict):
                result[path] = entry
    return result


changes = [line.split("\t", 1) for line in
           git("diff", "--no-renames", "--name-status", f"{BASE_SHA}...{HEAD_SHA}").splitlines()]

for _, path in changes:
    if not FILE_RE.match(path):
        errors.append(f"'{path}': not allowed in an extension submission")

for _, path in changes:
    match = FILE_RE.match(path)
    if not match:
        continue
    name = match.group(1)
    base_raw = show(BASE_SHA, path)
    head_raw = show(HEAD_SHA, path)
    base_entry = load_json(base_raw)

    if base_raw is not None:
        owner = owner_of((base_entry or {}).get("repo"))
        if owner != PR_AUTHOR:
            errors.append(f"'{name}' is owned by '{owner}'; you cannot change or remove it")
            continue

    if head_raw is None:
        continue

    if base_raw is None:
        if not NAME_RE.match(name):
            errors.append(f"'{name}': use lowercase letters, digits and hyphens")
        if name in RESERVED:
            errors.append(f"'{name}' is a reserved name")

    entry = load_json(head_raw)
    if not isinstance(entry, dict):
        errors.append(f"'{name}': invalid JSON")
        continue

    unknown = set(entry) - ALLOWED_KEYS
    if unknown:
        errors.append(f"'{name}': unknown keys {sorted(unknown)}")

    if owner_of(entry.get("repo")) != PR_AUTHOR:
        errors.append(f"'{name}': repo URL must be under github.com/{PR_AUTHOR}/")

    path_value = entry.get("path", "")
    if not valid_path(path_value):
        errors.append(f"'{name}': invalid path '{path_value}'")

    if not SHA_RE.match(str(entry.get("commit", ""))):
        errors.append(f"'{name}': commit must be a full 40-character SHA")
    elif owner_of(entry.get("repo")) == PR_AUTHOR and valid_path(path_value):
        pkg = check_package(entry["repo"], entry["commit"], path_value, name)
        if pkg is not None:
            check_version(name, pkg, entry, base_entry)

effective = entries_at(BASE_SHA)
for _, path in changes:
    if not FILE_RE.match(path):
        continue
    effective.pop(path, None)
    entry = load_json(show(HEAD_SHA, path))
    if isinstance(entry, dict):
        effective[path] = entry

sources = {}
for path, entry in sorted(effective.items()):
    key = (str(entry.get("repo", "")).lower().rstrip("/"), entry.get("path", ""))
    if key in sources:
        errors.append(f"'{path}' and '{sources[key]}' point at the same repo and path")
    else:
        sources[key] = path

if errors:
    print("Registry validation failed:")
    for line in errors:
        print(f" - {line}")
    sys.exit(1)
print("Registry validation passed.")