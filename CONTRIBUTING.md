# Contributing to Swim

Thanks for looking. Swim is young and changes fast; small, focused changes are the easiest to take in.

## The easiest way: from inside Swim

Swim is built from inside itself. On the first run it makes a workspace for its own repository, **Swim**: start a
thread there, describe the change, and its agent works on a branch of its own, runs the tests and shows you the result.
That agent reads [CLAUDE.md](CLAUDE.md), the map of the code, and follows its rules. You can read it too.

## Setting up by hand

```bash
git clone https://github.com/ereinach/swim.git
cd swim
uv run pytest                    # the whole suite; the desktop tests run too when Node is installed
uv run swim serve --dev          # the page reloads itself when the web app changes
```

Read [docs/CONCEPTS.md](docs/CONCEPTS.md) first, then the part of [CLAUDE.md](CLAUDE.md) about the module you touch.

## The rules that matter most

- **Keep it simple.** No new dependency, framework or build step without talking about it first in an issue.
  The web app is plain HTML, CSS and JavaScript, loaded as is.
- **Swim never writes outside `.swim/`** in a workspace folder on its own (one branch per thread aside).
- **Nothing leaves the computer without the owner's click**: sending, publishing, paying, merging over a conflict.
- **A new part gets its own files** (a module in `swim/`, a route module in `swim/routes/`, a `.js` and `.css` in
  `swim/web/`), rather than growing a shared one.
- **Run the tests** before saying a change works, and add one for what you changed.
- **Write plainly.** Code comments, docs and the interface say what a thing does in simple words.
- Works on macOS and Linux. Prefer the standard library; mark what is macOS-only and make it say so elsewhere.

## Reporting bugs and ideas

Open an issue. Swim can also write one for you: when an agent meets a bug in Swim, it drafts a report card in the
thread, with what it could find of the cause; Swim removes what looks private (names, addresses, keys, paths) and you
read and edit it before it is sent. Read it anyway: never paste mail, call or client content into an issue.

Security problems: see [SECURITY.md](SECURITY.md), not a public issue.

## License

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
