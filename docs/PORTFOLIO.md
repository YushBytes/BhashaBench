# BhashaBench as a portfolio project

Text to copy for a resume, a portfolio page or an interview. Every number here
can be checked in this repository. Change "I" to fit who did what.

## One line

BhashaBench finds out where a company's chatbot fails, in Hindi and English,
before its customers do.

## Short description

> Companies put chatbots in front of customers who mix Hindi and English, change
> their minds and leave details out. BhashaBench acts as that customer. You
> connect a bot and describe it in your own words. BhashaBench writes tests for
> exactly that, holds the conversations, and shows what went wrong, how
> serious it is, and the exact words. Fix the bot, repeat the same tests, and it
> shows what got better or worse.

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
- Turned a plain-language description of a chatbot into its own test suite with a
  local open-source model, and kept what counts as "right" outside the model, so
  the AI that writes a test cannot also decide that it passed.
- Measured the AI judge on hand-labelled conversations kept apart from tuning. On
  a new set of its known weak spots it went from 21 of 33 right to 28 of 28
  settled and 5 "not clear". Then read 60 real test conversations by hand:
  no false alarm, and 8 of 11 planted faults failed, 1 pointed out, 1 missed
  and 1 never exercised.
- Protected user-supplied links and keys: requests to private networks are
  blocked, bot keys are stored encrypted, and each workspace sees only its own
  data.
- Backed it with about 3,500 automated tests, run on every change in GitHub Actions
  with dependency and secret scanning.

## What to show in a two-minute demo

1. Start it with one command and sign up ([README](../README.md)).
2. Connect the broken clinic bot, describe it, and show how the AI's list can be
   corrected. Have ten tests written.
3. Open a finished result (they take minutes, so run one before the demo). Open a
   failure and show the bot's own words.
4. Point the bot at its repaired twin, choose **Test again**, and show what got
   fixed.

## Questions an interviewer may ask

**When rules and when an AI?** Whatever can be compared, a price or a time, is
compared by rules. The AI reads what rules cannot, such as "did it give medical
advice", and must point at the reply when it says the bot did something. The ready-made tests use
no AI at all, so two versions of a bot get the same conversation.

**How do you know the scoring is right?** A pass means the bot told the caller
the request was done. If the owner links their booking list, it also checks that
the booking was really saved. When our side breaks, the conversation is "not judged" and never counts against the bot.

**How do you know the AI judge is right?** It was measured on labelled sets it was
never tuned on ([GENERATED_TESTS.md](GENERATED_TESTS.md)). They are small and
written by one person, so the page says what they do not prove. The separate
**Ask the AI** button is an unproven opinion and never changes a result.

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
