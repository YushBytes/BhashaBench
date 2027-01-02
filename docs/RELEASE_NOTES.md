# Release notes

Accepted by the owner and merged into `main` on 2027-01-01. **Not released and not
publicly deployed.**

## Tests written for your bot

**New**

- Describe your bot in your own words. An AI turns that into a list you can
  correct, and writes 10, 25 or 50 tests from it.
- See every test before it runs. Change it, have it worded again, or remove it.
- An AI customer that answers what your bot really says: ordinary, confused,
  impatient, frustrated, forgetful, changing its mind, asking two things, or not
  taking no for an answer.
- Every failure shows your bot's own words, how serious it is, a possible cause
  marked as a guess, and what to try.
- "Not clear" is a result of its own, for conversations that prove nothing.
- Repeat a test on exactly the same conversations, all of them or only those
  that did not pass, and see what got fixed and what broke.
- Ask for a few more tests around one weak spot.
- Voice bots: test on a phone line, a noisy line, or with faster or slower
  speech.
- Three small practice businesses to try it on, each with a broken twin.

**Changed**

- Each bot has its own page.
- `bb-eval-7`: a written test is judged by its own checks. Results of the
  ready-made tests do not change.
- `bb-eval-8`: wrong opening days are noticed, and a booking for two times in
  one reply, or a refusal that may not have been kept, is "not clear" instead
  of passed. Results from before and after are not comparable for those.
- With voice testing switched on, a text bot is no longer sent through the speech
  tools too. That cost about 28 seconds in ten tests.

**Fixed**

- The server's log no longer holds a bot's cookies or its full address
  ([SECURITY.md](architecture/SECURITY.md)).
- An unreachable database is given up on after 10 seconds, not 130.

**Upgrade**

- One database migration, `b8d36fa1c427`. It only adds. Existing bots, tests and
  results are kept.
- Written tests need Ollama on the same computer. Without it, everything that
  worked before still works.

**Known limits** are listed in [GENERATED_TESTS.md](evaluation/GENERATED_TESTS.md).
