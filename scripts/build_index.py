#!/usr/bin/env python3
import json
import pathlib
import posixpath
import re
import subprocess
import sys
import tempfile

ENTRIES_DIR = pathlib.Path("extensions")
OUTPUT = pathlib.Path("extensions.json")

REPO_RE = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?$", re.I)
CATEGORY_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
ICON_EXTENSIONS = {".svg", ".png"}


class MetadataError(Exception):
    pass


def git(args, cwd):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def parse_repo(url):
    match = REPO_RE.match(url or "")
    if not match:
        raise MetadataError(f"not a GitHub repository URL: {url}")
    return match.group(1), match.group(2)


def safe_relative(path):
    normalized = posixpath.normpath(path)
    return (not posixpath.isabs(normalized)
            and normalized != ".."
            and not normalized.startswith("../"))


def fetch_commit(repo, sha, target):
    target.mkdir(parents=True, exist_ok=True)
    git(["init", "-q"], target)
    try:
        git(["fetch", "-q", "--depth", "1", repo, sha], target)
    except subprocess.CalledProcessError as error:
        raise MetadataError(f"cannot fetch {sha[:8]} from {repo}: {error.stderr.strip()}")


def raw_url(owner, repo_name, commit, rel_path):
    return f"https://raw.githubusercontent.com/{owner}/{repo_name}/{commit}/{rel_path}"


def read_metadata(entry, checkout):
    owner, repo_name = parse_repo(entry["repo"])
    sub = entry.get("path", "")
    join = lambda p: f"{sub}/{p}" if sub else p

    package_rel = join("package.json")
    try:
        package = json.loads(git(["show", f"FETCH_HEAD:{package_rel}"], checkout))
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        raise MetadataError("package.json missing or invalid at the pinned commit")

    description = package.get("description")
    if not isinstance(description, str) or not description.strip():
        raise MetadataError("package.json needs a non-empty description")

    metadata = {
        "description": description.strip(),
        "package_json": raw_url(owner, repo_name, entry["commit"], package_rel),
    }

    roxum = package.get("roxum") or {}
    if "category" in roxum:
        category = roxum["category"]
        if not isinstance(category, str) or not CATEGORY_RE.match(category):
            raise MetadataError(f"roxum.category is invalid: {category!r}")
        metadata["category"] = category

    if "icon" in package:
        icon = package["icon"]
        if not isinstance(icon, str) or not safe_relative(icon):
            raise MetadataError(f"icon path is invalid: {icon!r}")
        if pathlib.PurePosixPath(icon).suffix.lower() not in ICON_EXTENSIONS:
            raise MetadataError(f"icon must be one of {sorted(ICON_EXTENSIONS)}: {icon}")
        icon_path = posixpath.normpath(join(icon))
        try:
            git(["cat-file", "-e", f"FETCH_HEAD:{icon_path}"], checkout)
        except subprocess.CalledProcessError:
            raise MetadataError(f"icon file not found at the pinned commit: {icon_path}")
        metadata["icon"] = raw_url(owner, repo_name, entry["commit"], icon_path)

    return metadata


def main():
    entries = []
    failures = []

    with tempfile.TemporaryDirectory() as root:
        checkouts = {}

        for file in sorted(ENTRIES_DIR.glob("*.json")):
            name = file.stem
            try:
                data = json.loads(file.read_text())
                owner, _ = parse_repo(data["repo"])
                key = (data["repo"].lower().rstrip("/"), data["commit"])

                if key not in checkouts:
                    target = pathlib.Path(root) / f"{len(checkouts)}"
                    fetch_commit(data["repo"], data["commit"], target)
                    checkouts[key] = target

                entry = {
                    "name": name,
                    "author": owner,
                    "repo": data["repo"],
                }
                if data.get("path"):
                    entry["path"] = data["path"]
                entry["commit"] = data["commit"]
                entry.update(read_metadata(data, checkouts[key]))
                entries.append(entry)
            except (MetadataError, KeyError, json.JSONDecodeError) as error:
                failures.append(f"{name}: {error}")

    if failures:
        print("Index build failed:", file=sys.stderr)
        for line in failures:
            print(f"  - {line}", file=sys.stderr)
        sys.exit(1)

    OUTPUT.write_text(json.dumps({"extensions": entries, "count": len(entries)}, indent=2) + "\n")
    print(f"wrote {len(entries)} extension(s) to {OUTPUT}")


if __name__ == "__main__":
    main()