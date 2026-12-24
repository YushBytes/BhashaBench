// The "Connect a bot" rules against the backend they mirror.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { MAX_KEY_CHARS, MAX_URL_CHARS, MIN_KEY_CHARS, keyProblem, linkProblem } from "../lib/bot.ts";

const SERVICE = readFileSync(new URL("../../backend/app/services/integration_service.py", import.meta.url), "utf8");
const constant = (name) => Number(SERVICE.match(new RegExp(`^${name} = (\\d+)`, "m"))?.[1]);

describe("transcribed from the backend", () => {
  it("uses the server's bounds", () => {
    assert.equal(MIN_KEY_CHARS, constant("MIN_TOKEN_CHARS"));
    assert.equal(MAX_KEY_CHARS, constant("MAX_TOKEN_CHARS"));
    assert.equal(MAX_URL_CHARS, constant("MAX_URL_CHARS"));
  });
});

describe("linkProblem", () => {
  it("accepts a web address", () => {
    assert.equal(linkProblem(" https://bot.example.com/api "), null);
    assert.equal(linkProblem("http://127.0.0.1:8090"), null);
  });

  it("says what is wrong in the visitor's words", () => {
    assert.match(linkProblem(""), /Enter your bot's link/);
    assert.match(linkProblem("bot.example.com"), /Start the link with https/);
    assert.match(linkProblem("wss://bot.example.com"), /voice bot/);
    assert.equal(linkProblem("wss://bot.example.com/v1/voice", true), null);
    assert.match(linkProblem("https://bot.example.com", true), /wss:/);
    assert.match(linkProblem("https://admin:pw@bot.example.com"), /username or password/);
    assert.match(linkProblem("https://bot.example.com/#x"), /# part/);
  });
});

describe("keyProblem", () => {
  it("refuses a missing, short or spaced key without repeating it", () => {
    assert.match(keyProblem(""), /Enter/);
    assert.match(keyProblem("short"), /at least 16/);
    assert.match(keyProblem("has a space inside it ok"), /no spaces/);
    assert.ok(!keyProblem("shhh-secret").includes("shhh"));
    assert.equal(keyProblem("a".repeat(16)), null);
  });
});
