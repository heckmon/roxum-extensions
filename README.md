# Roxum Extensions Registry

This repository is the public registry of extensions for the Roxum IDE. It does not host extension code. Each extension lives in its own repository (or in a subdirectory of a repository) owned by its author. This registry only records where each extension is and which commit to use.

Roxum reads `extensions.json` from this repository to list available extensions. The file is generated automatically; you should never edit it by hand.

## How it works

1. Each extension has one file in `extensions/`, named after the extension.
2. The file points to a Git repository, an optional subdirectory, and a specific commit.
3. A pull request that changes these files is checked by an automated validator.
4. When a pull request is merged, a bot regenerates `extensions.json`.

## Publishing an extension

### Requirements

Before you publish, make sure that:

- Your extension is in a public GitHub repository.
- The repository contains a `package.json` file with a `name` and a non-empty `description`. If your extension is in a subdirectory, the file must be inside that subdirectory.
- The `name` in `package.json` matches the extension name you choose for the registry.
- You have tested the extension in Roxum at the commit you are submitting.
- You are the GitHub user who owns the repository. The repository URL must be under your own GitHub account.

### Extension names

Names must:

- Use only lowercase letters, digits, and hyphens.
- Be between 3 and 40 characters long.
- Start with a letter or digit.

The following names are reserved and cannot be used: `roxum`, `core`, `official`, `builtin`.

Once an extension is published, its name belongs to you. Only you can change or remove it.

### Step 1: Fork this repository

Fork `roxum/extensions` to your GitHub account and clone your fork:

```bash
git clone https://github.com/<your-username>/roxum-extensions
cd roxum-extensions
```

### Step 2: Find your commit

Go to your extension repository and get the full commit SHA you want to publish:

```bash
cd /path/to/your/extension
git rev-parse HEAD
```

The output is a 40-character hexadecimal string. Check that it exists in the repository:

```bash
git cat-file -t <sha>    # should print "commit"
```

Always pin a specific commit. Do not use branch names.

### Step 3: Create the entry file

Create a file in `extensions/` named after your extension. For example, to publish `csv-viewer`:

```json
// extensions/csv-viewer.json
{
  "repo": "https://github.com/your-username/csv-viewer",
  "commit": "8b3e1a5a7d2f7e6b5a3c1e0d9f8b4b6c6d4e3f2a"
}
```

If your extension is a subdirectory of a larger repository, add a `path` field:

```json
// extensions/roxum-py.json
{
  "repo": "https://github.com/your-username/rox",
  "path": "roxum-py",
  "commit": "4b8e1c0a9d2f7e6b5a3c1d0e9f8a7b6c5d4e3f2a"
}
```

The fields are:

| Field    | Required | Description                                                                 |
|----------|----------|-----------------------------------------------------------------------------|
| `repo`   | Yes      | HTTPS URL of the GitHub repository. Must be under your GitHub account.      |
| `commit` | Yes      | Full 40-character commit SHA.                                               |
| `path`   | No       | Directory inside the repository that contains the extension. Use only letters, digits, `-`, `_`, and `/`. No `..`. |

No other fields are allowed. The author is taken from the repository URL, so you do not need to add it.

### Step 4: Commit and open a pull request

```bash
git checkout -b add-csv-viewer
git add extensions/csv-viewer.json
git commit -m "Add csv-viewer"
git push -u origin add-csv-viewer
```

Open a pull request against `roxum/extensions:main`. Only add or change the files for your own extensions. Each pull request should contain changes to one extension. Pull requests that change other files, such as workflows, scripts, or `extensions.json`, are rejected.

### Step 5: Wait for the checks

The `verify` workflow runs automatically on your pull request. It checks:

- Only `extensions/<name>.json` files are changed.
- The file is valid JSON with only the allowed fields.
- The repository URL is under your GitHub account.
- The `path` is valid.
- The `commit` is a full SHA and exists in the repository.
- `package.json` exists at the given path, its `name` matches the extension name, and it has a description.
- No other entry in the registry points to the same repository and path.
- You are the owner of any existing entry you change or remove.

If a check fails, the workflow lists the problems. Fix them, push again to the same branch, and the checks run again.

A maintainer reviews the pull request before it can be merged.

## Updating an extension

To release a new version, push your changes to your extension repository, then get the new commit SHA with `git rev-parse HEAD`. Update the `commit` field in your entry file and open a new pull request. You can only change entries that you own.

## Removing an extension

Open a pull request that deletes your entry file from `extensions/`. You can only remove your own entries.

## What happens after a merge

When a pull request is merged into `main`, the `build-index` workflow regenerates `extensions.json` from the files in `extensions/`. The updated index is committed automatically. You do not need to do anything.

## Files in this repository

```
extensions/           One JSON file per extension. Contributors edit these.
extensions.json       Generated index. Do not edit by hand.
scripts/validate.py   Checks pull requests. Run by the verify workflow.
scripts/build_index.py  Builds extensions.json. Run after merges.
.github/workflows/    Automation for verification and index building.
.github/CODEOWNERS    Maintainers who must approve changes to automation.
```

Changes to `.github/` and `scripts/` are restricted to maintainers. Pull requests that modify them are rejected.

## Troubleshooting

**"repo URL must be under github.com/<you>/"**
The repository is not in your GitHub account. Move it to your account, or contact a maintainer about organization-hosted extensions.

**"commit must be a full 40-character SHA"**
Use the output of `git rev-parse HEAD`. Do not use short SHAs or branch names.

**"package.json missing or invalid"**
Check that the file exists at the path you gave (or at the repository root if you left out `path`), that it is valid JSON, and that the commit you pinned includes it.

**"package.json name is ..., expected ..."**
The `name` field in `package.json` must match the filename of your entry, without `.json`.

**"is owned by ..."**
You tried to change or remove an entry that someone else published. If you believe the entry is wrong, contact a maintainer.

**"not allowed in an extension submission"**
Your pull request changed files outside `extensions/`. Create a new branch with only your entry file.

## Questions

Open an issue in this repository if you have questions about publishing or if you think a check is wrong.