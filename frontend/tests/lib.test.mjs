// Frontend unit tests for lib/: run with `npm test` (node --test, Node 24
// strips TypeScript types natively, so no test framework is added).
//
// What these pin: the sign-in redirect cannot leave the site, dates read the
// same on the server and in the browser, and the API client builds the
// requests it claims to - same-origin credentials, dropped empty query
// values, the error envelope's message, and no fallback data on failure.

import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { ApiError, api, request } from "../lib/api/client.ts";
import { DISPLAY_LOCALE, formatDate, formatDuration, languageName, plural } from "../lib/format.ts";
import { safeNext } from "../lib/redirect.ts";

describe("formatters", () => {
  it("reads as words a visitor knows", () => {
    assert.equal(formatDuration(0.2), "1 ms");
    assert.equal(formatDuration(420.4), "420 ms");
    assert.equal(formatDuration(6240), "6.2 seconds");
    assert.equal(languageName("hi-IN"), "Hindi");
    assert.equal(plural(1, "conversation"), "1 conversation");
    assert.equal(plural(0, "conversation"), "0 conversations");
  });

  // A runtime-chosen locale or zone rendered one date on the server and
  // another in the browser, and React rejected the hydration (#418).
  it("does not depend on the runtime's locale or time zone", () => {
    assert.equal(DISPLAY_LOCALE, "en-IN");
    assert.match(formatDate("2026-11-20T20:48:00Z"), /^21 Nov 2026, 2:18/);
  });
});

describe("safeNext", () => {
  for (const ok of ["/app", "/app/runs", "/app/runs/abc?x=1", "/app?tab=1"]) {
    it(`follows ${ok}`, () => assert.equal(safeNext(ok), ok));
  }
  for (const bad of [null, "", "https://evil.example/app", "//evil.example/app", "/\\evil.example", "/appevil", "/login", "javascript:alert(1)"]) {
    it(`refuses ${String(bad)}`, () => assert.equal(safeNext(bad), "/app"));
  }
});

describe("request", () => {
  const realFetch = globalThis.fetch;
  afterEach(() => {
    globalThis.fetch = realFetch;
  });

  function stub(response) {
    const calls = [];
    globalThis.fetch = async (url, init) => {
      calls.push({ url: String(url), init });
      if (response instanceof Error) throw response;
      return response;
    };
    return calls;
  }

  it("builds the URL, drops empty query values and sends same-origin credentials", async () => {
    const calls = stub(new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    const body = await request("/api/v1/test-runs", {
      query: { limit: 5, status: undefined, mode: null, scenario: "" },
      headers: { cookie: "bb_session=x" },
    });
    assert.deepEqual(body, { ok: 1 });
    const url = new URL(calls[0].url);
    assert.equal(url.pathname, "/api/v1/test-runs");
    assert.deepEqual([...url.searchParams.keys()], ["limit"]);
    assert.equal(calls[0].init.credentials, "same-origin");
    assert.equal(calls[0].init.headers.cookie, "bb_session=x");
  });

  it("sends a JSON body with its content type", async () => {
    const calls = stub(new Response(JSON.stringify({}), { status: 200 }));
    await api.login("a@b.test", "pw");
    assert.equal(calls[0].init.method, "POST");
    assert.equal(calls[0].init.headers["content-type"], "application/json");
    assert.deepEqual(JSON.parse(calls[0].init.body), { email: "a@b.test", password: "pw", session_type: "cookie" });
  });

  it("uses each bot and test route with its own method", async () => {
    const cases = [
      [() => api.bots("p1"), "GET", "/api/v1/projects/p1/bot-integrations"],
      [() => api.updateBot("b1", { name: "x" }), "PATCH", "/api/v1/bot-integrations/b1"],
      [() => api.deleteBot("b1"), "DELETE", "/api/v1/bot-integrations/b1"],
      [() => api.tests("p1"), "GET", "/api/v1/projects/p1/bot-tests"],
      [() => api.stopTest("t1"), "POST", "/api/v1/bot-tests/t1/cancel"],
      [() => api.conversation("r1"), "GET", "/api/v1/test-runs/r1/turns"],
    ];
    for (const [call, method, path] of cases) {
      const calls = stub(new Response("{}", { status: 200 }));
      await call();
      assert.equal(calls[0].init.method ?? "GET", method, path);
      assert.equal(new URL(calls[0].url).pathname, path);
    }
  });

  it("starts a test with the chosen pack and languages", async () => {
    const calls = stub(new Response("{}", { status: 202 }));
    await api.startTest("b1", { pack: "appointment", languages: ["hi-IN"] });
    assert.equal(new URL(calls[0].url).pathname, "/api/v1/bot-integrations/b1/tests");
    assert.deepEqual(JSON.parse(calls[0].init.body), { pack: "appointment", languages: ["hi-IN"] });
  });

  it("surfaces the API's error message and status, with no fallback data", async () => {
    stub(new Response(JSON.stringify({ error: { type: "unauthenticated", message: "no valid session", status_code: 401 } }), { status: 401 }));
    await assert.rejects(request("/api/v1/auth/me"), (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 401);
      assert.equal(error.type, "unauthenticated");
      assert.equal(error.message, "no valid session");
      assert.equal(error.retryable, false);
      return true;
    });
  });

  it("tells a network failure from an HTTP one", async () => {
    stub(new TypeError("fetch failed"));
    await assert.rejects(request("/api/v1/health"), (error) => error instanceof ApiError && error.kind === "network" && error.retryable);
  });

  it("reports its own deadline as a timeout", async () => {
    globalThis.fetch = (_url, init) =>
      new Promise((_resolve, reject) => init.signal.addEventListener("abort", () => reject(init.signal.reason)));
    // AbortSignal.timeout's timer is unreferenced: with nothing else pending,
    // Node 22 exits the loop before it fires. A browser or the Next server
    // never does, so the test keeps the loop alive rather than the client
    // changing its timer.
    const keepAlive = setTimeout(() => {}, 5_000);
    try {
      await assert.rejects(
        request("/api/v1/health", { timeoutMs: 20 }),
        (error) => error instanceof ApiError && error.kind === "timeout",
      );
    } finally {
      clearTimeout(keepAlive);
    }
  });

  it("returns undefined for 204", async () => {
    stub(new Response(null, { status: 204 }));
    assert.equal(await api.logout(), undefined);
  });
});
