import json, os, pathlib, re, subprocess, sys, tempfile

HEAD = "head"
BASE_SHA, HEAD_SHA = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
PR_AUTHOR = os.environ["PR_AUTHOR"].lower()

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")
PATH_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_RE = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(\.git)?$", re.I)
FILE_RE = re.compile(r"^extensions/([a-z0-9][a-z0-9-]{2,39})\.json$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
RESERVED = {"roxum", "core", "official", "builtin"}
ALLOWED_KEYS = {"repo", "commit", "path"}

errors = []

def git(*args, cwd=HEAD):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout

def show(rev, path):
    try:return git("show", f"{rev}:{path}")
    except subprocess.CalledProcessError:return None

def parse_version(value):
    match = SEMVER_RE.match(str(value))
    return tuple(int(part) for part in match.groups()) if match else None

def history_entries(name):
    rel = f"extensions/{name}.json"
    result = []
    for commit in git("log", "--format=%H", BASE_SHA, "--", rel).split():
        raw = show(commit, rel)
        if raw is None:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        result.append((data.get("repo"), data.get("path", ""), data.get("commit")))
    return result

def version_at_commit(repo, path, commit):
    tmp = tempfile.mkdtemp()
    git("init", "-q", cwd=tmp)
    try:
        git("fetch", "-q", "--depth", "1", repo, commit, cwd=tmp)
        pkg_path = f"{path}/package.json" if path else "package.json"
        return json.loads(git("show", f"FETCH_HEAD:{pkg_path}", cwd=tmp)).get("version")
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return None

def check_version(name, pkg, entry, base_entry):
    current_text = pkg.get("version")
    current = parse_version(current_text)
    if current is None:
        errors.append(f"'{name}': package.json version must be MAJOR.MINOR.PATCH, found '{current_text}'")
        return

    if base_entry is not None and base_entry.get("commit") == entry["commit"]:
        return  # same commit as main, so nothing new is being released

    previous = []
    for repo, path, commit in history_entries(name):
        if not repo or not commit:
            continue
        text = version_at_commit(repo, path, commit)
        parsed = parse_version(text) if text else None
        if parsed is not None:
            previous.append((parsed, text))

    if not previous:
        return
    highest, highest_text = max(previous)
    if current <= highest:
        errors.append(
            f"'{name}': version {current_text} must be higher than the previous release "
            f"{highest_text}; bump the version in package.json"
        )

def owner_of(repo_url):
    m = REPO_RE.match(repo_url or "")
    return m.group(1).lower() if m else None

def valid_path(path):
    if path == "": return True
    parts = path.split("/")
    return (PATH_RE.match(path) is not None
            and ".." not in parts and "" not in parts)

def check_package(repo_url, sha, path, name):
    tmp = tempfile.mkdtemp()
    git("init", "-q", cwd=tmp)
    try:
        git("fetch", "-q", "--depth", "1", repo_url, sha, cwd=tmp)
    except subprocess.CalledProcessError:
        errors.append(f"'{name}': cannot fetch commit {sha[:8]} from {repo_url}")
        return None
    pkg_path = f"{path}/package.json" if path else "package.json"
    try:
        pkg = json.loads(git("show", f"FETCH_HEAD:{pkg_path}", cwd=tmp))
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        errors.append(f"'{name}': {pkg_path} missing or invalid at {sha[:8]}")
        return None
    if pkg.get("name") != name:
        errors.append(f"'{name}': {pkg_path} name is '{pkg.get('name')}', expected '{name}'")
    if not str(pkg.get("description", "")).strip():
        errors.append(f"'{name}': {pkg_path} needs a description")

    category = pkg.get("roxum", {}).get("category")
    if category is not None and not re.match(r"^[a-z][a-z0-9-]{1,31}$", str(category)):
        errors.append(f"'{name}': roxum.category must be lowercase letters, digits and hyphens")

    icon = pkg.get("icon")
    if icon is not None:
        icon_path = f"{path}/{icon}" if path else icon
        if not icon.lower().endswith((".svg", ".png")) or ".." in icon.split("/"):
            errors.append(f"'{name}': icon must be a relative .svg or .png path")
        elif subprocess.run(["git", "cat-file", "-e", f"FETCH_HEAD:{icon_path}"], cwd=tmp, capture_output=True).returncode != 0:
            errors.append(f"'{name}': icon file {icon_path} is missing at {sha[:8]}")
    return pkg

changes = git("diff", "--no-renames", "--name-status", f"{BASE_SHA}...{HEAD_SHA}").splitlines()
for line in changes:
    status, path = line.split("\t", 1)
    if not FILE_RE.match(path):
        errors.append(f"'{path}': not allowed in an extension submission")

for line in changes:
    status, path = line.split("\t", 1)
    m = FILE_RE.match(path)
    if not m:
        continue
    name = m.group(1)
    base_raw, head_raw = show(BASE_SHA, path), show(HEAD_SHA, path)

    if base_raw is not None:
        base_owner = owner_of(json.loads(base_raw)["repo"])
        if base_owner != PR_AUTHOR:
            errors.append(f"'{name}' is owned by '{base_owner}'; you cannot change or remove it")
            continue

    if head_raw is None:
        continue

    if base_raw is None:
        if not NAME_RE.match(name):
            errors.append(f"'{name}': use lowercase letters, digits and hyphens")
        if name in RESERVED:
            errors.append(f"'{name}' is a reserved name")

    try:
        entry = json.loads(head_raw)
    except json.JSONDecodeError:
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
    if not SHA_RE.match(entry.get("commit", "")):
        errors.append(f"'{name}': commit must be a full 40-character SHA")
    elif valid_path(path_value):
        pkg = check_package(entry["repo"], entry["commit"], path_value, name)
        if pkg is not None:
            base_entry = json.loads(base_raw) if base_raw is not None else None
            check_version(name, pkg, entry, base_entry)

def entries_at(rev):
    result = {}
    for path in git("ls-tree", "--name-only", rev, "extensions/").splitlines():
        if not FILE_RE.match(path):
            continue
        raw = show(rev, path)
        if raw is None:
            continue
        try:
            result[path] = json.loads(raw)
        except json.JSONDecodeError:
            pass
    return result

effective = entries_at(BASE_SHA)
for line in changes:
    status, path = line.split("\t", 1)
    if not FILE_RE.match(path): continue
    effective.pop(path, None)
    raw = show(HEAD_SHA, path)
    if raw is not None:
        try: effective[path] = json.loads(raw)
        except json.JSONDecodeError: pass

sources = {}
for path, entry in sorted(effective.items()):
    key = (entry.get("repo", "").lower().rstrip("/"), entry.get("path", ""))
    if key in sources:
        errors.append(f"'{path}' and '{sources[key]}' point at the same repo and path")
    else:
        sources[key] = path

if errors:
    print("Registry validation failed:")
    for e in errors:
        print(f" - {e}")
    sys.exit(1)
print("Registry validation passed.")
