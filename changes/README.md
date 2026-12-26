# What is new, one file per pull request

A pull request that people will notice adds one file here: `changes/<branch-name>.md`. The version number is not in the
pull request: a release (Actions -> Release -> Run workflow) takes the last released version and picks the next one, with
all pull requests merged until then.

```
feature
- First line for the people who use PRacing MR
- Second line
```

- First line: `feature` (0.19.1 -> 0.20.0), `fix` (0.20.0 -> 0.20.1) or `major` (0.20.1 -> 1.0.0).
- Then one or more lines that start with `- `. Studio shows them before it updates, so no technical details.
- No file: nothing new for the people who use it (documentation, tests, workflows).
- Several merged pull requests in one release: all their lines, and the biggest step.

Files that are already released are not used again and can be deleted at any time. Do not edit `VERSION`,
`studio/pracing_mr/__init__.py` or `CHANGELOG.md` for a release: the build fills them in (`packaging/next_version.py`).
