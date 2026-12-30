# Contributing

Bug reports, ideas and pull requests are welcome. For something large, open an issue first, so we can agree on it before you
spend time on it.

Found a security problem? Do not open an issue. [Report it privately](https://github.com/raheelriax/breview/security/advisories/new).

## Set up

You need a Mac with Apple silicon, Python 3.11 or newer, the GitHub CLI signed in (`gh auth login`), and
[Blood](https://blood-lang.org) in the version named in `app/package.blood`. Then follow
[Build from source](README.md#build-from-source). How the code is laid out is in [docs/design.md](docs/design.md#layout).

## Before you open a pull request

Run both, on a Mac:

    (cd service && .venv/bin/python -m tests)
    (cd app && blood check && blood test)

- Add a test for what you changed. For a bug, one that fails without your fix.
- Update `docs/guide.md` when something works differently for the user, and `docs/design.md` when the structure changes.
- Colours, sizes and icons come from `app/theme`. A test refuses them anywhere else.
- Never put private code or private repository names in screenshots, tests or descriptions.

## Pull requests

- One topic per pull request, on its own branch. If it builds on another open one, choose that branch as its base.
- The title becomes the commit on `main`, so write it like this: `fix: keep the focus in the text box`.
  It starts with `feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `build`, `ci`, `chore` or `revert`. Commits inside the
  branch can have any message.
- Fill in the template, and say what you did not test.
- It can be merged with green checks and one approval. The checks run the same tests on Linux. The tests of pictures need a
  Mac, so there they only run after the merge.
