# Contributing

Thanks for looking. Bug reports with a real scan are the most useful thing you can send; pull requests are welcome too.

## Before you open an issue

- Run `npm test` and say whether it passes.
- Name your scanner app and the format you exported (GLB, OBJ, E57, and so on).
- If you can share the file, crop it first. A whole-floor scan says a lot about a building, so cut a slice with `tools/redact.py` or crop it in your scanner app, and never post an address. A description of the room and the error you got is often enough.

## Running it

You need Python 3.9+ with numpy and Pillow, and Node 22+.

```
python3 -m pip install -r requirements.txt
npm test
npm run example
```

`npm test` runs five suites and prints one line each. CI runs the same command on every push and pull request.

## Pull requests

- Keep each one to a single change, and add a test when you fix a bug: `tests/test_robustness.py` is where awkward rooms and broken inputs live.
- If you change `viewer/viewer.js`, rebuild the bundle with `npm install && npm run build:viewer` and commit `viewer/dist/viewer.min.js` with it.
- New scan formats go in `tools/scanio.py`, with a round-trip case in `tests/test_formats.py`.
- New fixture sizes go in `catalog/fixtures.json`. Give the source or say they're typical.
- Every dimension the tools print carries its error bar. Please keep it that way.

## Support

This is a free tool kept up on a best-effort basis. Questions and show-and-tell go in [Discussions](https://github.com/XA-Security/fitout/discussions); bugs go in [Issues](https://github.com/XA-Security/fitout/issues).

By contributing you agree your work is released under the [MIT licence](LICENSE).
