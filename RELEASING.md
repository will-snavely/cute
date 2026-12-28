# Working on cute, and releasing it

## How work flows

- `main` always passes its tests, and the public site is built from it:
  every merge to `main` deploys the web editor to GitHub Pages. Nothing is
  pushed to it directly.
- Each piece of work (a feature, a fix) gets its own branch from `main`,
  named for it: `script-cues`, `fix-qlab-fade`. Keep it to one thing.
- When it's ready, open a pull request into `main`. CI runs the tests;
  merge when they pass. Delete the branch after.
- Add a line to `CHANGELOG.md` under **Unreleased** in the same pull request,
  for anything a user would notice.

## Versions

[Semantic versioning](https://semver.org), `MAJOR.MINOR.PATCH`. While cute
is in alpha it stays at 0.x:

- **0.x.0**: a release with new features (or changes in how things work).
- **0.x.y**: fixes only.
- **1.0.0**: when cute is called stable.

The library and the web editor share one version. cute-player is released
separately, with its own version.

The show file format has its own number, the `cute:` key in a show file
(now 1). It changes only when a file written for the new format can't be
read the old way; say so in the changelog when it does.

## Cutting a release

1. Make sure `main` is green, and that **Unreleased** in `CHANGELOG.md`
   lists what's in it.
2. On a branch (`release-0.2.0`):
   - `scripts/set-version.sh 0.2.0` sets the version in `pyproject.toml`
     and the web app's `package.json` and lock file.
   - In `CHANGELOG.md`, rename **Unreleased** to `[0.2.0] - YYYY-MM-DD`,
     add a fresh empty **Unreleased** above it, and update the links at
     the bottom.
   - Open a pull request and merge it.
3. Tag the merged commit on `main` and push the tag:
   ```sh
   git switch main && git pull
   git tag -a v0.2.0 -m "cute 0.2.0"
   git push origin v0.2.0
   ```
4. The Release workflow checks that the tag matches the manifests and
   makes a **draft** GitHub Release with the version's notes. 0.x releases
   are marked pre-release.
5. Look over the draft on GitHub (Releases), then publish it.
