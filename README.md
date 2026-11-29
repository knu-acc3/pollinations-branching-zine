# Branching Zine

[![Made with pollinations.ai](https://raw.githubusercontent.com/pollinations/pollinations/main/packages/ui/src/brand/badge-made-with.svg)](https://pollinations.ai/?ref=badge)

**A small world with many doors.** An [Agent Skills](https://agentskills.io) format creative workflow for Codex, Claude Code, and other compatible agents. Give it a story idea; Pollinations writes a branching literary microfiction, and the renderer makes a playable, printable, self-contained HTML zine.

Built for Pollinations quest [#20020](https://github.com/pollinations/pollinations/issues/20020). This is a repository-based agent skill, not a hosted web app.

![Actual offline demo screen — hand-authored fixture, not a live generation](screenshot.png)

## Try it without a key or a charge

Python 3.10+; no dependencies. Clone this repository, then:

```sh
python3 scripts/zine.py --from-json examples/clockwork-orchard.json --output output/orchard.html
```

Open `output/orchard.html` in a browser. Choices navigate passages. **Previous choice** lets you explore another branch, and a spoiler-conscious story map reveals titles only after you visit. Passage and ending counters track discovery during the current visit. Night reading and larger text improve comfort. **Print the zine** still includes every passage with destination references. The example is hand-authored, clearly labelled, and is not evidence of a live model generation.

## Make your own

```sh
python3 scripts/zine.py "An underwater library lends memories instead of books. Tender, strange, with three endings." --allow-paid-generation --output output/library.html
```

The CLI gives you an official Pollinations device authorization URL. Open it, inspect budget and expiry, and approve if acceptable. Generation uses your own balance through [Pollinations Pay](https://github.com/pollinations/pollinations/blob/main/BRING_YOUR_OWN_POLLEN.md); no developer-funded proxy or pasted API key. The token stays in memory. An existing `POLLINATIONS_API_KEY` environment variable is supported for already-configured environments. Do not put keys in commands, story briefs, source files, or screenshots.

The generation flag permits **one** text model request, using `openai/gpt-5.4-nano` by default (`--model` overrides). Actual model rates apply; the flag does not impose a dollar cap. Set a budget on the Pollinations authorization screen. No automatic paid retries, no telemetry, no remote dependencies in exported stories. If a response fails validation, no story is written and no second request is made.

The HTML and editable JSON are written together. Existing files are preserved; choose a new name for a revision. To change an ending offline, edit a copy of the JSON and render it with `--from-json`.

## Use as an agent skill

Point your compatible agent at this repository's `SKILL.md`, or copy this folder into your agent's documented skills directory under `branching-zine`. For example: **Use branching-zine to make a hopeful climate fiction about a lighthouse that guides migrating forests.** The skill guides briefing, spend consent, generation, route review, and delivery. Installing the skill does not spend credits or authorize Pollinations access.

## What is checked

- Every passage is reachable from the opening.
- Every passage has a path to an ending; no trapped loops or dangling choices.
- Unique safe identifiers, nonempty prose, bounded passage/choice counts.
- HTML escaping of all story text; story output cannot inject scripts or links.
- Device-flow pending, slowdown, denial and expiry handling.

```sh
python3 -m unittest discover -s tests -v
```

Tests use mocks and make no external requests. All 15 automated tests pass. Live paid generation has not been exercised for this initial version. Generated fiction still needs editorial review; this tool checks graph structure, not literary continuity. A failed network request can still have been billed upstream; retries are always an explicit decision.

## Files

`SKILL.md` is the portable agent workflow. `scripts/zine.py` handles auth, generation, validation and rendering. `examples/clockwork-orchard.json` is the free offline story; `examples/demo.html` is its rendered edition. `tests/test_zine.py` covers validation, escaping, and auth behavior.

MIT licensed. API and authorization behavior follow the [official Pollinations guide](https://github.com/pollinations/pollinations/blob/main/BRING_YOUR_OWN_POLLEN.md).
