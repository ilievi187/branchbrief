# BranchBrief

Draft Markdown release notes from a range of commits already present in a local Git repository. The command prints to stdout. It does not publish releases or modify worktrees, refs, or commits.

```sh
python3 branchbrief.py --repo /path/to/project --from v1.2 --to main
python3 branchbrief.py --repo /path/to/project --from v1.2 --to v1.3 > draft-v1.3.md
```

- **Range:** `--from` is excluded. It must be an ancestor of `--to` (default: HEAD). The target is included unless filtered by the merge policy. Unresolved refs, diverging ranges, and ranges larger than 250 entries are errors rather than incomplete drafts.
- **Merge policy:** by default merge commit entries are omitted, but unique non-merge commits on merged branches are included. `--include-merges` adds merge commit entries in addition; their subjects may duplicate details in child commits. A squash commit has no separate merged history and is listed like any ordinary commit.
- **Grouping:** conventional subjects such as `feat(cli): add option` and `fix: preserve spaces` become Feature/Fix entries. An exclamation mark in the type header such as `feat!: remove option` goes under Breaking changes. Only subjects and short IDs are displayed, so BREAKING CHANGE footers are not detected. Use `--plain` for one list with unchanged subject wording. Entries within each group use Git's topological order, newest branches first.
- **Review:** this is a draft from commit subjects, not a reconstruction of behavior. Review what belongs in public release notes. The shell's `>` operator can replace an output file; BranchBrief itself does not open one.

Python 3.10+ and Git on PATH. Tested on Ubuntu with Git 2.53.0. No Python dependencies. Existing local history is required; the tool does not fetch it.

```sh
python3 -m unittest -v
```

## Support

[Buy me a coffee](https://buymeacoffee.com/aurorauap)

MIT licensed.
