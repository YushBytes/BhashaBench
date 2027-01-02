# Documentation

Start with the [README](../README.md). These pages go deeper. All of it is
internal documentation of a proprietary product.

## Guides: using it and working on it

| Page | What it covers |
|------|----------------|
| [LOCAL_DEPLOYMENT](guides/LOCAL_DEPLOYMENT.md) | Run everything on Windows, step by step |
| [CONNECT_YOUR_BOT](guides/CONNECT_YOUR_BOT.md) | Connect a bot, and what to do when its format is unusual |
| [BOT_PROTOCOL](guides/BOT_PROTOCOL.md) | Our own text and voice formats |
| [VOICE](guides/VOICE.md) | Free speech tools for voice bots, and how accurate they are |
| [API](guides/API.md), [CLI](guides/CLI.md) | Every endpoint and command |
| [SCENARIO_FORMAT](guides/SCENARIO_FORMAT.md) | Writing a scripted conversation by hand |
| [DEVELOPMENT](guides/DEVELOPMENT.md) | Setup, configuration and commands for developers |
| [ENGINEERING_GUIDE](guides/ENGINEERING_GUIDE.md) | How a change is made, checked and pushed |
| [TESTING](guides/TESTING.md) | The test suite, module by module, and CI |
| [DEPLOYMENT](guides/DEPLOYMENT.md) | A plan for a server, with prices. Nothing is deployed |

## Architecture: how it works

| Page | What it covers |
|------|----------------|
| [ARCHITECTURE](architecture/ARCHITECTURE.md) | The design decisions and their reasons |
| [ENGINEERING_RULES](architecture/ENGINEERING_RULES.md) | What is easy to break in each subsystem |
| [PIPELINE](architecture/PIPELINE.md) | How one conversation runs, and how audio is degraded |
| [CALLER](architecture/CALLER.md) | The scripted customer |
| [DATABASE](architecture/DATABASE.md), [STORAGE](architecture/STORAGE.md) | Tables, migrations and recordings |
| [FRONTEND](architecture/FRONTEND.md) | Pages, design and rules of the website |
| [AUTH](architecture/AUTH.md), [SECURITY](architecture/SECURITY.md) | Sign-in, roles, controls and known gaps |
| [PROVIDERS](architecture/PROVIDERS.md) | Speech services, and what was verified live |
| [REPORTING](architecture/REPORTING.md) | Analytics, comparison and export in the API |
| [TELEPHONY](architecture/TELEPHONY.md) | Phone calls: mocked only |

## Evaluation: how a result is decided, and how often it is right

| Page | What it covers |
|------|----------------|
| [GENERATED_TESTS](evaluation/GENERATED_TESTS.md) | Tests written for one bot. **All measured results and known mistakes** |
| [EVALUATION](evaluation/EVALUATION.md) | The fixed rules of the ready-made tests |
| [JUDGE_VALIDATION](evaluation/JUDGE_VALIDATION.md) | How the optional "Ask the AI" opinion would be validated. Not done |
| [PHRASE_REVIEW](evaluation/PHRASE_REVIEW.md) | Phrases waiting for a fluent speaker, with the [Hindi conversations](evaluation/phrase-review/conversations-hi.md) |

## History

- [RELEASE_NOTES](RELEASE_NOTES.md): what changed in the accepted version. Nothing has been released.
- [archive/](archive/): the [original 15-phase plan](archive/DEVELOPMENT_ROADMAP.md),
  the [plan of the ready-made tests](archive/ONE_CLICK_TEST_PLAN.md) and the
  [work log](archive/EXECUTION_CHECKPOINT.md). Kept as a record, not kept up to date.
