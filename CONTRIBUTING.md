# Contributing

Bug reports and ideas are welcome in the [issues](https://github.com/MehulKumars/boardlift/issues). For a page that came out wrong, say which kind of video it was and at what time in the video. A picture of the page helps most. Please don't attach other people's lectures.

## Set up

```
git clone https://github.com/MehulKumars/boardlift && cd boardlift
python -m venv .venv && .venv/Scripts/activate      # source .venv/bin/activate on macOS and Linux
pip install -e .[dev]
boardlift
```

For the website, see [site/README.md](site/README.md).

## Before a pull request

```
bash scripts/check.sh         # lint and the quick tests. GitHub runs exactly this
bash scripts/check.sh --all   # also the slow tests, and the website if you touched it
```

`git config core.hooksPath .githooks` makes the first one run before every push. A change to documents only has nothing
to check. A Mac and the whole lecture are tried on GitHub every night when something changed. `--all` needs Node and
ffmpeg for the website.

- One topic per pull request, in small commits.
- The core runs in the app and on the website. If you change `src/boardlift/core`, both are tested automatically.
- Something that can go wrong needs a message that says what happened and what to do, in words anyone understands. In the core that is a `UserError`, on the website an entry in `site/app/words.js`.
- New stages or parts belong in [the architecture](docs/architecture.md).

By contributing you agree that your work is published under the [MIT licence](LICENSE).
