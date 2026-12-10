# Contributing to Swim

Thanks for looking. Swim is young and changes fast; small, focused changes are the easiest to take in.

## The easiest way: from inside Swim

Swim is built from inside itself. On the first run it makes a workspace for its own repository, **Swim**: start a
thread there, describe the change, and its agent works on a branch of its own, runs the tests and shows you the result.
That agent reads [CLAUDE.md](CLAUDE.md), the map of the code, and follows its rules. You can read it too.

### Send a change from inside Swim

Once the change works, the agent ends its reply with a **pull request card**: a title and a text saying what the
change does, why, and how it was tested, the files it changes, and **Open pull request**. Read and edit it, then click.
Swim forks the repository to your GitHub account if you have no fork yet, pushes the thread's branch there
(`swim-<thread id>`) and opens the pull request here. Changed more after a review? The card offers **Update pull
request**, which pushes again to the same one.

- **One token, pasted once on the card**: a classic GitHub token with the `public_repo` scope (a fine-grained token
  cannot write to a public repository you are not a member of). It is the one issue reports use, kept in
  Settings → Keys and never given to an agent.
- **Only what a thread made goes**: Swim refuses when the branch holds a commit the public repository does not have
  that was made outside a thread (your own local changes, a private history), or touches `private/`.
- The card's text is scrubbed of what looks private, as a report is. The code is not: read the diff on GitHub.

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
