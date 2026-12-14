# Compatibility and CI

Once a dialect is flying, every change to it is a question: will vehicles and ground
stations built from the old definition still understand the new one? MAVForge answers it
for each change, and can ask it on every pull request.

## What breaks compatibility

A receiver accepts a frame only if its checksum matches, and the checksum includes the
message's CRC_EXTRA: a hash of the message name and each base field's type, name and
array length, in wire order. So:

| Change | Effect |
|---|---|
| Rename a message or a base field, change a type or array length, add or remove a base field, reorder fields of the same size | **Breaking**: CRC_EXTRA changes, old and new peers silently drop each other's frames |
| Change a message ID, remove a message, change an enum entry's value | **Breaking** |
| Add a field after `<extensions/>` | **Compatible**: old receivers ignore it, new receivers read 0 from old senders |
| Add a message, an enum or an enum entry | **Compatible** |
| Rename an extension field or an enum entry, change a field's enum or units, remove an enum | **Source-only**: same bytes on the wire, but code generated from the old definition needs updating |
| Change a description | **Docs** |

## Compare two versions

```console
$ mavforge diff drone_health_v1.xml drone_health_v2.xml
   BREAKING DRONE_HEALTH: CRC_EXTRA 52 -> 128: old and new peers drop each other's packets
   BREAKING DRONE_HEALTH.vibe: renamed from vibration; base field names are part of CRC_EXTRA, so old and new peers drop each other's packets

Verdict: breaking
```

`diff` exits 1 when a change is breaking. It recognises a rename (a removed and an added field of the same type, at the same
position or as the only such pair) instead of reporting a removal and an addition.
The studio's Diff tab does the same against an XML file you load.

## Check a repository: `mavforge check`

`check` validates every dialect under the given paths and, with `--against`, compares
each file with its version at a git ref. Findings carry `file:line`:

```console
$ mavforge check message_definitions --against HEAD
message_definitions/drone_health.xml:21: error [COMPAT_CRC_EXTRA_CHANGED] DRONE_HEALTH: CRC_EXTRA 52 -> 128: old and new peers drop each other's packets
    hint: Peers built from the old definition will drop or misread this data.
message_definitions/drone_health.xml:26: error [COMPAT_FIELD_RENAMED] DRONE_HEALTH.vibe: renamed from vibration; base field names are part of CRC_EXTRA, so old and new peers drop each other's packets
    hint: Peers built from the old definition will drop or misread this data.
message_definitions/drone_health.xml:4: warning [VERSION_NOT_BUMPED] breaking changes since HEAD, but <version> is still 3
    hint: Increment <version> so receivers can tell the definitions apart.
message_definitions/drone_health.xml:30: notice [COMPAT_EXTENSION_ADDED] DRONE_HEALTH.esc_temp: new extension field; old receivers ignore it, new receivers read 0 from old senders
message_definitions/drone_health.xml: compatibility vs HEAD: breaking
1 dialect file(s): 2 error(s), 1 warning(s), 1 notice(s)
```

Options:

- `--format github` prints GitHub workflow commands, so findings appear as annotations on
  the pull request's changed lines, plus a job summary. `auto` (the default) picks it
  inside GitHub Actions.
- `--format sarif` or `--sarif FILE` writes SARIF for code-scanning tools; `--format json`
  for anything else.
- `--fail-on warning` fails on warnings too; `--allow-breaking` reports breaking changes
  as warnings (for a planned break).
- `--fetch-definitions` downloads upstream definitions if they are missing.

XML that is not a MAVLink dialect is skipped, so you can point it at a whole repository.

## GitHub Action

```yaml
# .github/workflows/dialect.yml
on: pull_request
jobs:
  dialect:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: arnavV456/mavforge@v0.5.1
        with:
          paths: message_definitions
```

`fetch-depth: 0` gives the action the history it compares with. Its inputs:

| Input | Default | Meaning |
|---|---|---|
| `paths` | `.` | Dialect files or folders, space separated |
| `against` | the pull request's base (or the previous commit on push) | Git ref to compare with; `none` only validates |
| `fail-on` | `error` | `error` or `warning` |
| `allow-breaking` | `false` | Report breaking changes as warnings |
| `sarif-file` | | Also write SARIF, for `github/codeql-action/upload-sarif` |
| `definitions` | download | An upstream `message_definitions/v1.0` folder |
| `definitions-ref` | `master` | Branch, tag or commit of mavlink/mavlink to download; pin a commit for repeatable results |
| `private-definitions` | | Folders of private dialects to check against |
| `python-version` | `3.12` | Python used to run MAVForge |

## pre-commit

```yaml
repos:
  - repo: https://github.com/arnavV456/mavforge
    rev: v0.4.0
    hooks:
      - id: mavforge-check      # validate
      - id: mavforge-compat     # validate + compare with HEAD
```

## Merging dialects

```bash
mavforge merge company.xml camera.xml -o merged.xml
mavforge merge company.xml --expand -o flat.xml     # also merge in everything they include
```

`merge` combines files into one dialect and reports duplicate IDs, names and enum clashes
between them. The studio's Merge tab does the same.
