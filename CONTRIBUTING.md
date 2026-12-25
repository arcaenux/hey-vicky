# Contributing

Thanks for helping. For anything bigger than a small fix, open an issue first, so we can agree on the idea before you
spend time on it.

## Set up

```sh
uv sync                    # install everything, including the test tools
uv run pytest              # run the tests; they need no internet and no keys
uv run ruff check .        # look for mistakes
uv run ruff format .       # tidy the layout
```

On Linux without a screen, put `QT_QPA_PLATFORM=offscreen` in front of the test command.

## The Windows app

The folder `packaging` holds the recipes for `HeyVicky-Setup.exe`, and GitHub builds it. To try it, open **Actions**, then
**Windows app**, and choose **Run workflow**. The installer is at the bottom of the finished run.

For a new version, change it with `uv version 0.3.0`, push, and publish a release with the tag `v0.3.0`. The installer is
added to the release by itself.

## Rules of the code

- **One way in.** Every message goes through `core.py`, and only `brain.py` talks to an AI model.
- **Private by default.** Memories stay on the computer. The microphone stays off until the user turns it on.
- **Ask first.** A tool that deletes, sends, posts or spends something needs a clear yes from the user each time.
- **Nothing hardcoded.** Models, addresses and keys come from `.env`. Never commit a key, and never log one.
- **Windows and Linux.** If something works on only one of them, the rest must still run on the other.
- **Simple code.** Short functions, clear names, type hints, and a docstring on public functions.
- **Few dependencies.** Explain in the pull request why a new one is needed.

Add a test for new behaviour. Tests must not use the internet.

By contributing, you agree that your work is shared under the project's licence, GPL-3.0.
