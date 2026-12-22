# Working on this repository

- **Nothing from a project goes in**: no names, links, messages, settings or state of anybody who uses the tool, in files, commits, issues or pull requests. Examples and tests are invented. The lines of a pull request's description that say who asked for it may stay there.
- **Nothing is hard-coded.** What a board may want to change is a limit in `board.yaml` with a default. Before you add a setting, find the value out. No agent, provider or git host gets special treatment, with one exception: only a host itself can say who may read a repository, so `HOSTS`, `LINK` and `ELSEWHERE` in `coordinator.py` hold how the three largest are asked and how links to them look.
- **One file, no packages.** `coordinator.py` needs Python 3.9 or later and git, on Linux, macOS and Windows. Only the tests need packages: pytest and PyYAML.
- **No text goes around the check.** Whatever a command puts on a board passes `leaves()` in `coordinator.py`. When in doubt it refuses: what is not known to be public is private.
- **An error never says how to get around a rail.** Agents take what it says for an instruction. It names the page of the guide that tells a person.
- **Agents pay for each call and each word.** Show something where they look anyway, once, and in few words. What they read at their start never changes: no date, number or name goes into it.
- **A guard rail has four parts**: `coordinator.py` holds it, `guard_rails.py` finds a breach, the tests show both, and `docs/guard-rails.md` describes it.
- **The files on a board are a promise.** Boards outlive a version of the tool. Read what older versions wrote, and describe every change in `docs/format.md`.
- **Changes come by pull request**, with a test that fails without the change. Run `python3 -m pytest -q`. No test may reach the network.
