# Agentic Poker Assistant

A study assistant for No-Limit Texas Hold'em, 6-max, 100bb cash games. Ask it about a hand, your odds, a preflop range
or a poker concept, in a terminal or over a local HTTP API. Every number in an answer comes from a precomputed table or
a calculator tool, never from the model's memory.

**A study tool, not gambling advice.**

Status: Working tool (local); hosted mode built and tested in mock mode, not deployed.

## What it does

It answers four kinds of study questions:

- **Hand situations**: "I am on the BTN with AQo, CO opens to 2.5bb. What are the standard options?"
- **Statistics**: "I have a flush draw on the flop. What are my odds of hitting by the river?", "AKo vs QQ preflop?"
- **Preflop ranges by position**: "What hands should I open from the cutoff?", labeled as a baseline with its source.
- **Concepts**: "What is the difference between implied odds and pot odds?"

Each answer has a fixed shape: the answer first, then each number with its source (a table row or a tool call), the
assumptions and a confidence line. The assistant keeps your preferences, a short study log and a few recent hands
(as hand classes, never exact cards) across sessions; you can view or wipe that memory with one command. It refuses
or redirects requests outside poker study, prompt-injection attempts and gambling encouragement.

## Why every number comes from a table or a tool

General chatbots quote poker math from memory and are often wrong. Here the model (Claude, through the Anthropic API)
plans the answer and picks the tools, but it does not supply the figures:

- **Tables**, computed by exact enumeration (preflop equity vs a random hand: a seeded Monte Carlo estimate, 2 million
  samples per hand) and checked against references: preflop equity vs a random hand, heads-up matchups, hand-category odds, draw odds, outs to equity, pot odds and combos; plus baseline opening
  ranges by position (`projects/agentic-poker-assistant/data/tables/`).
- **Calculators**: pot odds, required equity, EV of a call, SPR, combos with dead cards, draw probability, and hand
  vs hand or hand vs range equity from a small C helper.
- **An output gate** checks every draft before you see it. Each number must match a value in a tool result from this
  turn or in your own message, and each cited source must be a table or tool used this turn (the gate does not check
  that the cited row is the one that produced the number). A draft that fails is repaired once; if it still fails, you get "I can't answer that reliably"
  instead of an unsourced figure.

On the 50-question golden set, the last live run (2026-12-08) scored 98 of 100 points and delivered no untraceable
number. Details: [`docs/EVAL_REPORT.md`](projects/agentic-poker-assistant/docs/EVAL_REPORT.md).

## Demo

One live ask (Claude Sonnet 5.5, 2026-12-14, cost about 0.02 USD). The figure comes from the draw-odds table, and the
answer says which row:

![A live answer to "I have a flush draw on the flop. What are my odds of hitting by the river?": 35.0% with 9 outs, sourced to table:draw_probs#flush_draw|flop->river](docs/images/live-ask-flush-draw.png)

## Quickstart

Tested on macOS with Python 3.11+ and a C compiler (`cc`, from the Xcode command line tools). npm is optional:
without it, memory uses a local file instead of the Memory MCP server.

```bash
git clone https://github.com/omergeiger/agentic-poker-assistant.git
cd agentic-poker-assistant/projects/agentic-poker-assistant
scripts/setup.sh                 # venv, requirements, C helper, tables, Memory MCP server
```

Without a key, mock mode runs everything offline. It shows the answer format but gives no numbers:

```bash
PSA_LLM=mock .venv/bin/python -m poker_assistant ask "what is a flush draw?"
env -u ANTHROPIC_API_KEY PSA_LLM=mock .venv/bin/python -m pytest -q      # the test suite
.venv/bin/python -m poker_assistant eval --mode mocked                   # the offline eval harness
```

Live answers need an Anthropic API key. Set `ANTHROPIC_API_KEY`, or put the line `ANTHROPIC_API_KEY=...` in a file
outside the repo and set `POKER_ASSISTANT_KEY_FILE` to its path. Then:

```bash
.venv/bin/python -m poker_assistant chat         # interactive
.venv/bin/python -m poker_assistant ask "what are my odds with a flush draw on the flop?"
.venv/bin/python -m poker_assistant serve        # HTTP API on 127.0.0.1:8787
```

Each question has a cost cap (`cost_cap_usd`, default 0.08 USD, in `config/default.yaml`). It is checked before every
model call against an estimate, so the last call can take the actual cost slightly over it. The full
guide, with the HTTP endpoints, memory commands, the live-play policy and the hosted mode, is the product README:
[`projects/agentic-poker-assistant/README.md`](projects/agentic-poker-assistant/README.md).

## Repo map

```
projects/agentic-poker-assistant/   The product: code (src/), tables and concept notes (data/), golden set
                                    (eval/), tests, and the PRD, design, test plan and eval report (docs/)
steering/agentic-poker-assistant/   Human directives and the team's shared state, as used while building it
auto-outputs/agentic-poker-assistant/docs/
                                    One write-up per agent turn, per build cycle
loop.py, watch_cycle.py, src/, tests/, .claude/, config.yaml, CLAUDE.md
                                    The agent-team template the product was built with (not needed to use it)
```

## How it was built

Built with the [Adaptable Agent Team](https://github.com/omergeiger/adaptable-agent-team) template, history kept: a
team of Claude Code agents (product manager, poker domain expert, architect, developer, QA engineer, DevOps engineer)
wrote the PRD, design, code, tests and eval over 43 cycles, steered by human directives in `steering/`. The template
builds on [Autonomous Company](https://github.com/MaxMiksa/Autonomous-Company) (MIT).

## License

MIT, see [LICENSE](LICENSE).

Built by Omer Geiger - [omergeiger.com](https://omergeiger.com)
