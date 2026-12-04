#!/usr/bin/env python3
"""Draft Markdown release notes from one local Git commit range."""
import argparse
from dataclasses import dataclass
import html
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


MAX_COMMITS = 250
OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
CONVENTIONAL = re.compile(r"([a-z][a-z0-9-]*)(?:\(([^():]+)\))?(!)?:\s+(.+)\Z")
PUNCT = re.compile(r"([\\\x60*_[\]{}()#!|~])")
SECTIONS = (
    "Breaking changes", "Features", "Fixes", "Performance", "Documentation",
    "Maintenance", "Other changes", "Merge commits",
)
GROUPS = {"feat": "Features", "fix": "Fixes", "perf": "Performance", "docs": "Documentation",
          **dict.fromkeys(("build", "chore", "ci", "refactor", "style", "test"), "Maintenance")}


class BriefError(Exception):
    """The range or local Git operation could not be verified."""


@dataclass(frozen=True)
class Commit:
    sha: str
    parents: str
    subject: str

    @property
    def merge(self):
        return len(self.parents.split()) > 1


def git(repo, *args, allow=(0,)):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="")
    # Git hooks can export repo-scoped variables; respect --repo instead.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_NAMESPACE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_INDEX_FILE"):
        env.pop(name, None)
    try:
        p = subprocess.run(
            ["git", "--no-pager", "--no-replace-objects", "-C", str(repo), *args],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        )
    except FileNotFoundError as e:
        raise BriefError("git was not found on PATH") from e
    except subprocess.TimeoutExpired as e:
        raise BriefError(f"git {args[0]} timed out") from e
    if p.returncode not in allow:
        reason = p.stderr.decode("utf-8", "replace").splitlines()
        extra = f": {plain(reason[-1])[:500]}" if reason else ""
        raise BriefError(f"git {args[0]} failed{extra}")
    return p


def resolve(repo, ref):
    record = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    value = record.stdout.decode("ascii", "replace").strip()
    if not OID.fullmatch(value):
        raise BriefError("Git did not return a valid commit ID")
    return value


def read_range(repo, lower, upper, include_merges=False):
    a, b = resolve(repo, lower), resolve(repo, upper)
    check = git(repo, "merge-base", "--is-ancestor", a, b, allow=(0, 1))
    if check.returncode:
        raise BriefError("--from must be an ancestor of --to (or the same commit); "
                         "the refs may be diverged or local history is shallow")
    options = [
        "log", "--topo-order", "--no-decorate", "--no-show-signature",
        "--no-notes", "--no-color", "--no-patch", "--encoding=UTF-8",
        f"--max-count={MAX_COMMITS + 1}", "-z", "--pretty=tformat:%H%x00%P%x00%s",
    ]
    if not include_merges:
        options.append("--no-merges")
    raw = git(repo, *options, f"{a}..{b}", "--").stdout
    if not raw:
        return a, b, []
    if not raw.endswith(b"\0"):
        raise BriefError("unexpected Git log output")
    fields = raw[:-1].split(b"\0")
    if len(fields) % 3:
        raise BriefError("unexpected Git log records")
    if len(fields) // 3 > MAX_COMMITS:
        raise BriefError(f"range exceeds {MAX_COMMITS} commits; select a smaller range")
    commits = []
    for i in range(0, len(fields), 3):
        sha = fields[i].decode("ascii", "replace")
        parents = fields[i+1].decode("ascii", "replace")
        if not OID.fullmatch(sha) or any(not OID.fullmatch(p) for p in parents.split()):
            raise BriefError("unexpected Git commit IDs in log")
        subject = fields[i+2].decode("utf-8", "replace")
        commits.append(Commit(sha, parents, subject))
    return a, b, commits


def plain(value):
    # Strip terminal controls and directional/invisible formatting characters.
    clean = "".join(ch for ch in value.replace("\t", " ") if unicodedata.category(ch) not in {"Cc", "Cf", "Cs"})
    return " ".join(clean.split())


def escape(value):
    cleaned = PUNCT.sub(r"\\\1", html.escape(plain(value), quote=False))
    return re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", re.sub(r"^([+-])(?=\s)", r"\\\1", cleaned))


def group(commit):
    if commit.merge:
        return "Merge commits", commit.subject
    m = CONVENTIONAL.fullmatch(commit.subject)
    if not m:
        return "Other changes", commit.subject
    kind, scope, breaking, description = m.groups()
    if not breaking and kind not in GROUPS:
        return "Other changes", commit.subject
    category = "Breaking changes" if breaking else GROUPS[kind]
    return category, f"{scope}: {description}" if scope else description


def render(lower, upper, commits, include_merges, grouped):
    policy = "included" if include_merges else "omitted; merged non-merge commits are included"
    lines = ["# Draft release notes", "", f"Range: \x60{lower[:12]}..{upper[:12]}\x60", "",
             f"Commit entries: {len(commits)}. Merge commits: {policy}.", ""]
    if not commits:
        return "\n".join(lines + ["No matching commits in this range.", ""])
    by_section = {}
    for commit in commits:
        section, summary = group(commit) if grouped else ("Changes", commit.subject)
        line = f"- {escape(summary).strip() or '(no subject)'} (\x60{commit.sha[:12]}\x60)"
        by_section.setdefault(section, []).append(line)
    for section in (SECTIONS if grouped else ("Changes",)):
        if section in by_section:
            lines += [f"## {section}", "", *by_section[section], ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Local Git repository (default current directory)")
    parser.add_argument("--from", dest="lower", required=True, metavar="REF", help="Base commit or tag, excluded")
    parser.add_argument("--to", dest="upper", default="HEAD", metavar="REF", help="Target commit or tag, included (default HEAD)")
    parser.add_argument("--include-merges", action="store_true", help="Include merge commits as additional entries")
    parser.add_argument("--plain", action="store_true", help="Keep a single list instead of grouping conventional subjects")
    args = parser.parse_args()
    try:
        if not args.repo.is_dir():
            raise BriefError("--repo must name a local directory")
        lower, upper, commits = read_range(args.repo, args.lower, args.upper, args.include_merges)
        sys.stdout.write(render(lower, upper, commits, args.include_merges, not args.plain))
    except (BriefError, OSError) as exc:
        print(f"branchbrief: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
