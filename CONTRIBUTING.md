# Contributing

## Local setup

Use Docker Compose, Make and OpenSSL. Run `make up` for the [local portal](README.md).
For host-side tests, install Python 3.13 and Node.js with npm, then run `make bootstrap`.

On a fresh checkout, `make up` and `make test` generate a random database password in
the ignored root `.env` file. Keep this file private. If it already exists, set
`PLATFORM_DB_PASSWORD` yourself. Never paste expanded Compose configuration into a PR.

**Existing PostgreSQL volume** — Changing an environment variable does not reset
the stored role password. Before upgrading, connect to the running database with
`docker compose exec db psql -U workspace -d workspace`, run `\password workspace`,
and enter a new random password from your password manager. Save the same value
as `PLATFORM_DB_PASSWORD` in the root `.env` with mode 600. Run `make up` again.
Keep the volume intact.

## Branches and pull requests

Branch from current `main` using `<type>/<short-description>`. Use lowercase words
and digits separated by single hyphens. Examples include `feat/import-history`,
`fix/worker-retry`, `codex/update-docs` and `release/v0-2-0`.

New branches must match this pattern.

```regex
^(main|(feat|fix|docs|refactor|test|perf|build|ci|chore|revert|release|codex)/[a-z0-9]+(-[a-z0-9]+)*)$
```

1. Keep the change focused and add regression tests for fixes.
2. Run `make test` for database changes, `make test-demo` for the simulator and
   portal, `make test-live` for Compose rollouts or `make test-aws` for AWS emulation.
   See [testing](docs/testing.md) for prerequisites.
3. Review `git diff --cached` before committing. With `detect-secrets==1.5.0`
   installed, scan the working files with
   `git ls-files -co --exclude-standard -z | xargs -0 detect-secrets-hook --no-verify`.
   Keep real keys, tokens and database dumps outside Git. Rotate exposed credentials.
4. Open a PR into `main`. Describe the behavior change, tests run and compatibility
   impact. Resolve review threads and merge through GitHub after checks pass.

### Repository setup

The first commit initializes an empty repository. Once initialized, all updates to
`main` go through PRs. An administrator can import [the ruleset](.github/main-ruleset.json)
under **Settings → Rules → Rulesets → New ruleset → Import a ruleset**.
Confirm enforcement is active and GitHub Actions is enabled. The rules cover
`main` and the default branch, block deletion and force pushes, and require
`version` and `secrets-scan` on an up-to-date PR. There are no bypass actors.
[CODEOWNERS](.github/CODEOWNERS) requests review. Approval is optional while
there is a single maintainer. Two additional GitHub rulesets restrict branch
creation. [Allowed prefixes](https://github.com/GFibrizo/developer_platform/settings/rules/29945048)
reserves `main` and permits only the listed types with one slash.
[Lowercase slug](https://github.com/GFibrizo/developer_platform/settings/rules/29945061)
blocks unsupported characters and leading, trailing or repeated hyphens.

## Releases

The portal, backend and both OpenAPI documents share one stable
[Semantic Versioning](https://semver.org/) number. The compatibility contract
covers documented HTTP endpoints, request and response schemas, and supported
configuration. Fixture build numbers and deployment revisions are independent.

Choose the highest applicable increment for all changes since the last tag.

| Change | Increment | Example |
| --- | --- | --- |
| Compatible fix | patch | 1.2.3 → 1.2.4 |
| Compatible feature or deprecation | minor | 1.2.3 → 1.3.0 |
| Incompatible change to the stable contract | major | 1.2.3 → 2.0.0 |

During initial development, use a minor bump for breaking changes and explain
migration steps. Use 1.0.0 when the public contract is stable.

1. Prepare a release PR from `main`. Run `python3.13 scripts/version.py --bump minor`
   with the chosen increment. Ordinary PRs leave the version unchanged.
2. Check the diff, run `python3.13 scripts/version.py` and the relevant tests,
   then include release notes and migration instructions in the PR.
3. After merge, check out the merged commit on `main`. For example, verify
   `python3.13 scripts/version.py --tag v0.2.0`, then run
   `git tag -a v0.2.0 -m "Release 0.2.0"` and `git push origin v0.2.0`.
   Publish the notes after the tag workflow passes. Never move a published tag.

CI checks version agreement and the increment against the PR base. On a
`v*` tag it checks the version and ancestry on `main`. Reviewers decide whether
the increment fits the compatibility impact.
