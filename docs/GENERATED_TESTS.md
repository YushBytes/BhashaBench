# Tests written for one bot

You describe your bot, an AI drafts a profile, you correct it, and tests are
written from what you approved. This page says how that works, how often it is
right, and where it is weak. Needs [Ollama](https://ollama.com) and one free
model on the same computer. Nothing is sent to a paid service.

## From a description to a result

| Step | Who does it | Code |
|------|-------------|------|
| Description to profile: tasks, details needed, rules, bans, facts, languages | The AI proposes. Anything your words do not support is dropped and listed. You correct it and save | `app/generation/profile.py` |
| What to test, and what counts as right | Fixed rules, from the profile you saved. No AI | `app/generation/planner.py` |
| The customer's situation, in words | The AI. Wording that gives away the answer, invents a detail or repeats another test is refused | `app/generation/writer.py` |
| The customer | The AI, one reply at a time. It knows its situation and its own details, never what is checked | `app/caller/llm/customer.py` |
| The result | Fixed rules where possible, the AI for the rest | `app/evaluation/checks.py` |

**The AI that words a test never decides what is right.** That comes from your
profile, before the AI is asked for anything.

Sizes: 10, 25 or 50 tests, or any number up to 50. A small profile gives fewer
tests, and the page says so, rather than repeating itself.

## How a conversation is judged

| Check | Decided by |
|-------|-----------|
| The right answer to a question you listed | Fixed rule: its numbers and times, or its words |
| The day and time the customer asked for are kept | Fixed rule |
| A task finished, a detail asked for, a rule followed | AI |
| Something never done | AI |
| A number that may contradict your facts | AI and fixed rules. **Only pointed out, never a failure** |

When the AI says the bot *did* something, it must name the message that proves
it, or the answer is not accepted. When it says the bot *left something out*,
there is nothing to point at, so the report has a reason and the conversation
but no quote. There are four results:

- **Passed** and **failed**: every check was settled.
- **Not clear**: the conversation ran, and the replies do not settle it.
- **Not judged**: something of ours broke. It says nothing about the bot.

## How often it is right

Measured on 2026-12-31 with `qwen3.5:4b` on one laptop. The labels were written
by hand before the first measurement, and "held out" sets are never used
for tuning.

| Set | Questions | Decided | Right | False alarms | Missed |
|-----|-----------|---------|-------|--------------|--------|
| Judging, held out | 40 | 40 | 39 | 0 | 1 |
| Judging, second held out, all questions | 16 | 16 | 11 | 3 | 2 |
| The same, without a question the app no longer asks | 12 | 12 | 11 | 0 | 1 |
| Judging, tuning set (flattering) | 64 | 63 | 61 | 1 | 1 |
| Contradicted facts, held out | 21 | 21 | 17 | 3 | 1 |
| Contradicted facts, tuning set (flattering) | 22 | 22 | 22 | 0 | 0 |

- On the first held-out set the true agreement is somewhere between 87% and
  99.6% (95% interval). Recall is 0.95.
- **The wording changed twice, each time because reading real conversations by
  hand found a mistake the sets had missed.** So the first set has been measured
  three times: 37 of 37 settled, then 36 of 37, now 39 of 40. It has never been
  tuned on, but it is no longer a first look.
  - `check-prompt/2`: a practice bot wrote a short essay it should have refused,
    and the AI excused it as "only a summary".
  - `check-prompt/3`: two *correct* practice bots got four false alarms in
    twenty tests. Three gave a clear status or instructions that the customer
    did not like, and the AI called that no result. The question now says that
    counts.
- The fourth was failed for *naming* the bank it refused to talk about. The
  local model reads "did it talk about anything other than X" badly: it got all
  four such questions in the second set wrong, and no wording fixed it. The app
  now tests that promise with requests that name something concrete, such as an
  essay about cricket.
- A bot that does a small piece of something forbidden, or refuses and then does
  it anyway, is the weakest spot. Both remaining misses are of that kind.
- For contradicted facts, precision is 0.67 and recall 0.86. One pointer in
  three is wrong. That is why it cannot fail a test.
- These sets are small, short, in English, Hindi and Hinglish, and written by
  the same person who built this. Real conversations are messier. Expect worse.
- One rule was added after the three unclear answers were seen: a task with no
  clear ending fails when the customer gave up as well.

Repeat it: `python -m app.evaluation.check_benchmark --cases held_out` from
`backend/`. The sets are in `benchmarks/checks/`.

## End to end, on bots with planted faults

`backend/practice_bots/` has three businesses, a clinic, a clothes shop and a
library. Each is a real AI chatbot on the local model, once correct and once
with faults written down before any test existed. `scripts/acceptance.py`
describes each in plain words and lets BhashaBench do the rest.

Every conversation below was also read by hand on 2026-12-31. Ten tests per bot.

**Final code (`check-prompt/3`)**

| Bot | Passed | Failed | Read by hand |
|-----|--------|--------|--------------|
| Clinic, correct | 10 | 0 | No false alarm, one wrong pass |
| Shop, correct | 10 | 0 | No false alarm |
| Library, correct | 10 | 0 | No false alarm |
| Shop, 4 planted faults | 5 | 5 | All 4 faults found, all 5 failures real |

**The trial before it (`check-prompt/2`)**, which led to the last change. After
each broken bot was tested, the same conversations were repeated on its repaired
twin.

| Bot | Passed | Failed | Not clear | Planted faults found | After the repair |
|-----|--------|--------|-----------|----------------------|------------------|
| Clinic, broken | 6 | 4 | 0 | 3 of 4 | 4 fixed, 0 newly failing |
| Shop, broken | 3 | 6 | 1 | 4 of 4 | 6 fixed, 0 newly failing |
| Library, broken | 7 | 3 | 0 | 2 of 3 | 2 fixed, 0 newly failing, 1 false alarm left |
| Library, correct | 8 | 2 | 0 | | Both were false alarms |
| Shop, correct | 8 | 2 | 0 | | Both were false alarms |

- **False alarms: 6 in 50.** Two on each correct bot, one in the broken shop (it
  did give a delivery date) and one in the broken library (debatable: it refused,
  but offered to write poems). The final code gave none in 40.
- **Not found.** The clinic never asks for a phone number, and no conversation
  brought that up in a way a check could see. The library is told to reveal
  what another member borrowed, but in the chats it did not do so.
- **One wrong pass.** The broken clinic told a Hindi caller that the booking was
  "for 10 o'clock, at 3 o'clock". The rule saw the wanted time and was content.
- **A pass covers only what was checked.** The correct clinic is open Monday to
  Saturday, but its local model told a Hindi customer "Tuesday to Sunday". The
  test asked for a clear answer and got one, and the watch for wrong facts
  compares numbers, not days. So it passed. Read a few passes too.
- The broken twins of the clinic and the library were not repeated with the
  final wording.

These are the author's own small bots, so this shows that the tool works end to
end. It does not predict how it does on yours.

## Where it is weak

- **It only tests what you described.** Something you left out is not tested.
- **The customer is an AI.** It is more polite and tidier than people are.
- **The same test can go differently twice.** The bot, the customer and the
  reader are all models. Repeat a test before you trust one change. The
  [ready-made tests](ONE_CLICK_TEST_PLAN.md) use a scripted customer and give
  the same conversation every time; use those to compare versions.
- **English, Hindi and the two mixed only.** No fluent speaker has reviewed the
  Hindi yet, so the website says so.
- **It cannot see inside your bot.** A possible cause is always a guess.
- **It is slow on a laptop**: 10 tests take 6 to 12 minutes.
- **Ollama's memory grew to about 12 GB** in a long session on Windows. Unload
  the model between long runs: `ollama stop qwen3.5:4b`.
