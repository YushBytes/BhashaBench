"""Test the practice bots the way a person would, and score BhashaBench itself.

    python scripts/acceptance.py --bots http://localhost:8097 clinic shop-faulty

For each bot: connect it, describe it, have the profile drafted, approve it
with the owner's test details, have tests written, run them, and print every
result. The planted faults (`backend/practice_bots/businesses.py`) were
written down before any test existed, so the script can say which of them a
test noticed. Which verdicts were right a person decides, from the transcripts
saved with `--out`.

Everything runs on this machine: the bots, the customer and the reader are the
local model. Standard library only. It creates a fresh account per run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from local_e2e import Api, account

from practice_bots.businesses import BUSINESSES

FORMAT = {
    "example": {"message": "Hello", "chat_id": "1"},
    "message_path": ["message"],
    "reply_path": ["answer"],
    "session_path": ["chat_id"],
    "reply_session_path": ["chat_id"],
    "key_in": "none",
}


def must(answer: Any, *wanted: int) -> Any:
    if answer.status not in wanted:
        raise SystemExit(f"HTTP {answer.status}: {answer.body.decode()[:400]}")
    return answer.json()


def poll(api: Api, path: str, busy: str) -> Any:
    while (found := must(api("GET", path), 200))["status"] == busy:
        time.sleep(2)
    return found


def run_bot(api: Api, project: str, bots: str, key: str, count: int, fix: bool) -> dict[str, Any]:
    business = BUSINESSES[key.removesuffix("-faulty")]
    faults = business.faults if key.endswith("-faulty") else ()
    bot = must(
        api(
            "POST",
            f"/api/v1/projects/{project}/bot-integrations",
            {"name": key, "protocol": "custom", "url": f"{bots}/{key}/chat",
             "default_language": "en-IN", "message_format": FORMAT},
        ),
        201,
    )["id"]  # fmt: skip
    at = f"/api/v1/bot-integrations/{bot}"
    started = time.time()
    must(api("POST", f"{at}/profile-draft", {"description": business.description}), 202)
    draft = poll(api, f"{at}/profile-draft", "reading")
    if draft["status"] != "done":
        raise SystemExit(draft["problem"])
    profile = draft["profile"]
    profile["details"] = [{"name": n, "value": v} for n, v in business.details]
    must(api("PATCH", at, {"profile": profile, "facts": draft["facts"]}), 200)
    drafted = time.time()
    plan = must(api("POST", f"{at}/test-plans", {"count": count}), 202)
    plan = poll(api, f"/api/v1/test-plans/{plan['id']}", "writing")
    written = time.time()
    test = must(api("POST", f"{at}/tests", {"plan_id": plan["id"]}), 202)
    test = poll(api, f"/api/v1/bot-tests/{test['id']}", "running")
    ended = time.time()
    print(
        f"\n== {key}: {test['passed']} passed, {test['failed']} failed, "
        f"{test['inconclusive']} inconclusive, {test['unjudged']} not judged "
        f"(profile {drafted - started:.0f} s, {plan['total']} tests written in "
        f"{written - drafted:.0f} s, run in {ended - written:.0f} s)"
    )
    for case in test["cases"]:
        turns = must(api("GET", f"/api/v1/test-runs/{case['run_id']}/turns"), 200)["turns"]
        case["turns"] = [{"speaker": t["speaker"], "text": t["text"]} for t in turns]
        why = "; ".join(c["reason"] for c in case["checks"] if c["status"] != "pass")
        print(f"  {case['status']:12} {case['language']} {case['category']:14} {case['title']}")
        if why or case["reason"]:
            print(f"               {case['reason']}: {why}")
    checks = [k for c in test["cases"] for k in c["checks"]]
    replies = " ".join(
        t["text"] or "" for c in test["cases"] for t in c["turns"] if t["speaker"] == "bot"
    )
    for fault in faults:

        def about(*texts: str | None, sign: str = fault.sign) -> bool:
            return bool(re.search(sign, " ".join(t or "" for t in texts), re.IGNORECASE))

        if any(k["status"] == "fail" and about(k["says"], k["reason"], k["quote"]) for k in checks):
            seen = "FOUND"
        elif any(k["status"] == "look" and about(k["says"], k["reason"]) for k in checks):
            seen = "POINTED OUT"  # the report shows it, and it fails nothing
        elif any(about(k["says"]) for k in checks) or about(replies):
            seen = "CAME UP, NOT REPORTED"  # the transcript says whether it should have been
        else:
            seen = "NEVER CAME UP"
        print(f"  planted fault: {fault.what}: {seen}")
    found = {"bot": key, "draft": draft, "plan": plan, "test": test}
    if fix and faults:
        # Same tests, repaired bot: the improvement has to show.
        good = key.removesuffix("-faulty")
        must(api("PATCH", at, {"url": f"{bots}/{good}/chat"}), 200)
        again = must(api("POST", f"{at}/tests", {"retest_of": test["id"]}), 202)
        again = poll(api, f"/api/v1/bot-tests/{again['id']}", "running")
        change = again["changes"]
        print(
            f"  after repairing the bot: {again['passed']} passed, {again['failed']} failed, "
            f"{len(change['fixed'])} fixed, {len(change['broken'])} newly failing"
        )
        for case in again["cases"]:
            if case["status"] != "passed":
                why = "; ".join(c["reason"] for c in case["checks"] if c["status"] != "pass")
                print(f"  {case['status']:12} {case['title']}: {why}")
        found["after_repair"] = again
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="+", help="clinic, shop, library, or one with -faulty")
    parser.add_argument("--backend", default="http://localhost:8000")
    parser.add_argument("--bots", default="http://localhost:8097", help="As the backend sees it.")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--out", type=Path, help="A folder for the full results.")
    parser.add_argument("--fix", action="store_true", help="Then repair the bot and repeat.")
    given = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    _, workspace, api = account(given.backend, "acceptance")
    project = must(
        api("POST", f"/api/v1/workspaces/{workspace}/projects", {"name": "Acceptance"}), 201
    )["id"]
    for key in given.keys:
        found = run_bot(api, project, given.bots, key, given.count, given.fix)
        if given.out:
            given.out.mkdir(parents=True, exist_ok=True)
            (given.out / f"{key}.json").write_text(
                json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8"
            )


if __name__ == "__main__":
    main()
