# BhashaBench as a portfolio project

Text to copy for a resume, a portfolio page or an interview. Every number here
can be checked in this repository. Change "I" to fit who did what.

## One line

BhashaBench finds out where a company's chatbot fails, in Hindi and English,
before its customers do.

## Short description

> Companies put chatbots in front of customers who mix Hindi and English, change
> their minds and leave details out. BhashaBench acts as that customer. You
> connect a bot by pasting one example message, click **Test my bot**, and it
> holds ten conversations with it. You get one page: what went wrong, how
> serious it is, and the exact words. Fix the bot, test again, and it shows what
> got better or worse.

## Resume bullets

Pick two or three.

- Built a full-stack platform (Next.js, FastAPI, PostgreSQL, Docker) that tests
  customer-service chatbots by holding real conversations with them in Hindi,
  English and a mix of both.
- Designed a connector that works out a chatbot's message format from one
  example, so a bot can be tested without changing its code.
- Wrote a rule-based simulated customer and scorer, so results are repeatable
  and a team can see exactly what changed between two versions of a bot.
- Extended it to voice bots with free local speech tools. Measured that a popular
  speech model misheard Hindi clock times, and replaced it with one that heard
  all 45 test sentences correctly.
- Added an optional AI reviewer that runs on a free open-source model on the
  user's own computer, and kept it apart from the score because its accuracy is
  not proven yet.
- Protected user-supplied links and keys: requests to private networks are
  blocked, bot keys are stored encrypted, and each workspace sees only its own
  data.
- Backed it with about 3,500 automated tests, run on every change in GitHub Actions
  with dependency and secret scanning.

## What to show in a two-minute demo

1. Start it with one command and sign up ([README](../README.md)).
2. Connect the practice bot, press **Try it**, then **Test my bot**.
3. Open the result: it fails two of ten on purpose, when the caller is
   vague about what they want. Open one and read where it went wrong.
4. On that conversation, press **Ask the AI** (needs Ollama).

## Questions an interviewer may ask

**Why rules and not an AI model for the customer and the score?** The same bot
must get the same test each time, or a changed score means nothing. It is also
free and explains itself.

**How do you know the scoring is right?** A pass means the bot told the caller
the request was done. If the owner links their booking list, it also checks that
the booking was really saved. When our side breaks, the conversation is "not judged" and never counts against the bot.

**How do you know the AI reviewer is right?** We don't yet. It is labelled as an
opinion. [JUDGE_VALIDATION.md](JUDGE_VALIDATION.md) says how it would be proven:
at least 100 conversations judged by people first.

**What was hard?** Letting strangers type in a link that the server then calls.
The address is checked, and the connection is pinned to the address that was
checked, so it cannot be switched to a private one afterwards
([SECURITY.md](SECURITY.md)).

**How would it scale?** Tests run inside the API process today, with a limit on
how many run at once. The next step is a separate worker with a queue; results
are already saved step by step, so a restart costs one conversation, not the
whole test.

## What not to claim

It is not hosted publicly and has no real customers yet. It has been tested on
its own practice bots, not on a company's bot. Voice tests
run on your own computer, with computer-made voices and not real people's, and no
real phone call has been made. The Hindi has not been reviewed by a fluent speaker.
