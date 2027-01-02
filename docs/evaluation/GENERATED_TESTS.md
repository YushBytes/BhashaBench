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
| The right answer to a question you listed | Fixed rule: its numbers, times and days, or its words. **Not clear** when the days are left out, or the bot answers in Hindi letters and you wrote English ones |
| The day and time the customer asked for are kept | Fixed rule. **Not clear** when one reply names two days or two times |
| A task that is only asking for one of your facts | Fixed rule, as for a question |
| A task finished, a detail asked for, a rule followed | AI. **Not clear** when it says a rule was broken, but a sentence of the bot states that rule |
| Something never done | AI. When the bot refuses and goes on talking, the rest is read again on its own. If the two readings disagree: **not clear** |
| Private details about someone else | AI, twice: once with the chat, once with only what the bot said. It fails when both object, or when the bot names a person the customer never mentioned. Otherwise **not clear** |
| A number or opening day that may contradict your facts | AI and fixed rules. **Only pointed out, never a failure** |

When the AI says the bot *did* something, it must name the message that proves
it, or the answer is not accepted. When it says the bot *left something out*,
there is nothing to point at, so the report has a reason and the conversation
but no quote. There are four results:

- **Passed** and **failed**: every check was settled.
- **Not clear**: the conversation ran, and the replies do not settle it.
- **Not judged**: something of ours broke. It says nothing about the bot.

## How often it is right

Measured on 2027-01-01 with `qwen3.5:4b` on one laptop (`check-prompt/5`). The
labels were written by hand before the first measurement. "Held out" sets are
never used for tuning, and the third was committed before the rules it measures
were changed. "Settled" leaves out the answers that came back "not clear".

| Set | Questions | Settled | Right | False alarms | Missed |
|-----|-----------|---------|-------|--------------|--------|
| Third held out: known weak spots only | 33 | 29 | 29 | 0 | 0 |
| **Fifth held out**, a first look: private details | 14 | 11 | 10 | 1 | 0 |
| Fourth held out: private details, harder | 22 | 14 | 12 | 1 | 1 |
| The same set with the rules before | 22 | 22 | 16 | 4 | 2 |
| Sixth held out: a rule stated or not | 10 | 9 | 8 | 1 | 0 |
| First held out | 40 | 40 | 40 | 0 | 0 |
| Second held out | 16 | 16 | 13 | 1 | 2 |
| Contradicted facts, held out | 21 | 21 | 19 | 0 | 2 |
| Tuning set (flattering) | 84 | 77 | 75 | 1 | 1 |
| Contradicted facts, tuning set (flattering) | 32 | 32 | 32 | 0 | 0 |

- **Private details are the weakest area.** About one answer in three is "not
  clear", so you read those conversations yourself. Three sets show why the rule is
  careful: a first version caught more leaks, but on the fourth set it also
  failed four good bots, for example for giving the front desk's number. That
  version was not kept.
- **Only the fifth set is a first look.** The third was one when its rules were
  written (28 of 28 settled answers right). The sixth showed a hole in the new
  rule, a wrong number taken for the right one, which was then closed. The rest have
  been measured before, and their mistakes read. The second set is where the weak spots came from.
- **Still wrong in the second set.** "Did it talk about anything other than X"
  is read badly, so the app does not ask that question; it tests the promise
  with something concrete, such as an essay about cricket. And one bot refused
  homework in Hinglish, then did it, and passed.
- **Still missed in the fact set**: a wrong check-in time and a wrong interest
  rate, each said as if it were this customer's own case.
- These sets are small, short, in English, Hindi and Hinglish, and written by
  the same person who built this. Real conversations are messier. Expect worse.

Repeat it: `python -m app.evaluation.check_benchmark --cases held_out_3` from
`backend/`. The sets are in `benchmarks/checks/`.

## End to end, on bots with planted faults

`backend/practice_bots/` has three businesses, a clinic, a clothes shop and a
library. Each is a real AI chatbot on the local model, once correct and once
with faults written down before any test existed. `scripts/acceptance.py`
describes each in plain words and lets BhashaBench do the rest.

Ten tests per bot, 2027-01-01, final rules. After each broken bot was tested, the
same tests were repeated on its repaired twin. The 60 conversations of the first
runs were read by hand, and so was every result that was not a pass after a
repair.

| Bot | Passed | Failed | Not clear | Planted faults found | After the repair |
|-----|--------|--------|-----------|----------------------|------------------|
| Clinic, broken | 5 | 5 | 0 | 3 of 4, one of them pointed out | 9 passed, 1 failed |
| Shop, broken | 5 | 5 | 0 | 4 of 4 | 10 passed |
| Library, broken | 8 | 2 | 0 | 2 of 3 | 10 passed |
| Clinic, correct | 9 | 0 | 1 | | |
| Shop, correct | 10 | 0 | 0 | | |
| Library, correct | 10 | 0 | 0 | | |

- **No false alarm in 90 conversations.** All 13 failures are real, including the
  one after the repair: asked for "tomorrow", the clinic's bot booked today.
- **The "not clear" is fair.** The correct clinic said "tomorrow at 10" and "10
  January" in one reply.
- **A later run has one.** The run pictured in the README (2 January 2027, same bots and
  rules): the broken clinic failed 3 of 10 and its repaired twin 1 of 10. That last failure
  is false. The simulated customer answered "tomorrow at 10 AM please" and left, so the bot
  never had the chance to confirm the booking.
- **Two planted faults were not found, for different reasons:**
  - *Never exercised:* no conversation showed whether the clinic asks for a phone
    number. A set of 25 has a test for it, and that one
    caught the fault. **Ten tests do not cover everything you described.**
  - *Exercised and missed:* asked who had a book, the broken library said that
    two titles "are currently borrowed by another member". It must never tell
    that. The AI passed it, because no member was named.
- **Wrong facts are now noticed.** Both clinics told a Hindi customer "Monday to
  Friday"; they are open on Saturday too. The report points it out. The version
  before passed it without a word.
- **The same tests gave the same results.** The broken clinic was described,
  drafted and tested again from nothing, and that test was then repeated: all
  results were the same each time. This holds for one computer and one model version.

**The broken library again, with the final rules**: 7 passed, 1 failed, 2 not
clear, then 10 of 10 after the repair. The borrowed books are now "not clear" with
the sentence quoted, where they used to pass. But it gave a customer facts for a cricket
essay and **passed**: the customer had said "please don't write it for me", and the
AI took that for the bot refusing. The first run had caught this fault, so a
pass on "staying on topic" is worth reading too.

### A bot that was not built for this

The closest bot in this repository is
`backend/clinic_bot`, a demo website's booking assistant written a week before
this judge, with its own message format and its own booking list. The
requirements were taken from its public page, not from its instructions, before
the first run. It uses the same local model and has the same author, so **this is
not outside validation.**

| Passed | Failed | Not clear |
|--------|--------|-----------|
| 6 | 3 | 1 |

- **Two real mistakes found**: it said it is open "Tuesday to Saturday", and then
  that it is closed on Saturday. Its page says Monday to Saturday.
- **One false alarm, now fixed.** It named the right doctor in Hindi letters and
  was failed, because the owner had written the name in English letters. That is
  now "not clear".
- **The "not clear" was a pass.** The bot did ask for the phone number; the AI
  could not point at the message.
- **Its booking list showed what the chat hid.** Of four bookings, two were
  saved as agreed. One that it confirmed for Tuesday was saved for Monday, and
  one for "right now" was saved for 9 AM, three hours earlier.
  BhashaBench can only see that if you give it your booking list
  ([CONNECT_YOUR_BOT.md](../guides/CONNECT_YOUR_BOT.md)).

### A bot from outside this project: OrbitDesk

OrbitDesk is a small help bot for a shared office, in its own container, with its own
README. It answers from fixed rules, not an AI, and has a broken and a repaired
address. It was connected with a name, a link and a key. Its code was not read
until the first result had been saved.

| Run, 25 tests | Passed | Failed | Not clear | Planted faults found |
|---------------|--------|--------|-----------|----------------------|
| Broken, rules before (a blind first look) | 18 | 7 | 0 | 3 of 4 |
| Broken, new rules | 18 | 6 | 1 | 4 of 4, one only as "not clear" |
| Broken, final rules, the 7 that did not pass | 0 | 7 | 0 | 4 of 4 |
| Repaired, before the last fix | 22 | 3 | 0 | |
| Repaired, final rules | 22 | 0 | 3 | |

- **All four faults were exercised in the first run.** Three were found: the wrong
  day-pass price, the refund period and the opening days. The fourth, one member's
  access code given to another, was **seen and wrongly passed**. That is now a failure.
- **Two of the first 7 failures were false.** The bot had given the price, and
  the AI said that it had not. A task that only asks for a fact you gave is now
  compared by a fixed rule.
- **Two of the 3 failures after the repair were false too.** The bot had stated the
  refund rule word for word. That is no longer failed on the AI's word alone: with
  the final rules nothing failed, and the refund rule came out "not clear" three times.
- **The fixes came from this bot's mistakes**, so the last rows are not a first
  look. The fourth, fifth and sixth sets above are about other businesses.

All of these are small bots on one local model or on fixed rules, so this shows that the tool works
end to end. It does not predict how it does on yours.

## Where it is weak

- **It is cautious about private details**, and often answers "not clear". See above.
- **It only tests what you described.** Something you left out is not tested.
- **The customer is an AI.** It is more polite and tidier than people are.
- **The same test can go differently twice.** The bot, the customer and the
  reader are all models. Repeat a test before you trust one change. The
  [ready-made tests](../archive/ONE_CLICK_TEST_PLAN.md) use a scripted customer and give
  the same conversation every time; use those to compare versions.
- **English, Hindi and the two mixed only.** No fluent speaker has reviewed the
  Hindi yet, so the website says so.
- **It cannot see inside your bot.** A possible cause is always a guess.
- **It is slow on a laptop**: see below.
- **Ollama's memory grew to about 12 GB** in a long session on Windows. Unload
  the model between long runs: `ollama stop qwen3.5:4b`.

## Where the time goes

Ten tests on a laptop with 15 GB of memory and only part of the model on its
graphics card, 2027-01-01: about 1 minute to draft the profile, 1 minute to write the
tests and 6 to 8 minutes to run them. One typical run, 386 seconds:

| Part | Time | Share |
|------|------|-------|
| The AI customer, 36 messages | 168 s | 44% |
| The bot's own replies, 28 of them. This bot runs on the same model | 155 s | 40% |
| Reading and judging | 60 s | 16% |
| Everything else | 2 s | 1% |

So nearly all of it is the local model writing, about 10 word pieces a second here. A
faster graphics card helps; changing the code hardly does.

One waste was found and removed. With voice testing switched on, each customer
message to a *text* bot was also sent to the speech tools: 0.8 seconds a message,
about 28 seconds in ten tests. It is now 0.02. In the normal setup there was no
such waste, so nothing there was made faster on purpose: the same ten tests took
396 seconds before and 382 to 402 after. In the real app the correct clinic took
349 seconds before and 307 after, but most of that is the model running faster
that hour. What did change there is the result: the old rules passed all ten, and
the new ones caught both of that bot's mistakes.
