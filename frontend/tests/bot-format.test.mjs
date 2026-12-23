// Working out a bot's message format from one example message and reply.

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { draftOf, fieldLabel, readFormat } from "../lib/bot-format.ts";

const read = (example, reply, more = {}) =>
  readFormat({ ...draftOf(), example: JSON.stringify(example), reply: JSON.stringify(reply), ...more });

describe("what we suggest", () => {
  const cases = [
    ["a flat body", { message: "Hello", session_id: "a1" }, { reply: "Hi", session_id: "a1" }, ["message"], ["reply"], ["session_id"], ["session_id"]],
    ["a sender id the bot does not return", { sender: "u1", message: "Hello" }, [{ recipient_id: "u1", text: "Hi" }, { image: "x" }], ["message"], [0, "text"], ["sender"], null],
    [
      "a list of messages",
      { model: "m", messages: [{ role: "system", content: "Be kind" }, { role: "user", content: "Hello" }] },
      { id: "x", choices: [{ index: 0, message: { role: "assistant", content: "Hi" } }] },
      ["messages", 1, "content"],
      ["choices", 0, "message", "content"],
      null,
      null,
    ],
    ["a status beside the reply", { query: "Hello", user: "u" }, { message: "ok", data: { answer: "Hi" } }, ["query"], ["data", "answer"], ["user"], null],
    ["only text back", { text: "Hello" }, "Hi", ["text"], [], null, null],
    ["names we do not know", { foo: "Hello" }, { bar: "Hi" }, ["foo"], ["bar"], null, null],
  ];
  for (const [name, example, reply, message, answer, session, replySession] of cases) {
    it(name, () => {
      const { format } = read(example, reply);
      assert.deepEqual(
        [format.message_path, format.reply_path, format.session_path, format.reply_session_path],
        [message, answer, session, replySession],
      );
    });
  }
});

describe("what the visitor chooses", () => {
  const example = { title: "t", text: "Hello", session_id: "s" };
  const reply = { text: "Hi", note: "n", session_id: "s" };

  it("beats the suggestion, and none means none", () => {
    const { format } = read(example, reply, { message: '["title"]', answer: '["note"]', session: "" });
    assert.deepEqual(format.message_path, ["title"]);
    assert.deepEqual(format.reply_path, ["note"]);
    assert.equal(format.session_path, null);
    assert.equal(format.reply_session_path, null);
  });

  it("is dropped when a new example no longer has it", () => {
    assert.deepEqual(read(example, reply, { message: '["gone"]' }).format.message_path, ["text"]);
  });
});

describe("what we warn about", () => {
  it("a bot that is told nothing about earlier messages", () => {
    assert.equal(read({ text: "Hello" }, "Hi").forgets, true);
    assert.equal(read({ text: "Hello", session_id: "a" }, "Hi").forgets, false);
    assert.equal(read({ messages: [{ role: "user", content: "Hello" }] }, "Hi").forgets, false);
  });

  it("a language fixed in the example", () => {
    assert.equal(read({ text: "Hello", lang: "en" }, "Hi").fixedLanguage, true);
    assert.equal(read({ text: "Hello" }, "Hi").fixedLanguage, false);
  });
});

describe("what cannot be used", () => {
  for (const [name, example, reply, field] of [
    ["nothing pasted", "", "", "example"],
    ["half a message", '{"message": "Hel', "{}", "example"],
    ["a list, not an object", "[1]", "{}", "example"],
    ["no text to replace", '{"n": 1}', '{"reply": "Hi"}', "example"],
    ["a reply with no text", '{"m": "Hello"}', '{"ok": true}', "reply"],
  ]) {
    it(name, () => {
      const result = readFormat({ ...draftOf(), example, reply });
      assert.equal(result.format, null);
      assert.ok(result.problems[field]);
    });
  }

  it("a header with no name", () => {
    assert.ok(read({ m: "Hello" }, "Hi", { keyIn: "header" }).problems.keyHeader);
  });
});

describe("a saved bot", () => {
  const saved = {
    example: { text: "Hello", chat: 1 },
    message_path: ["text"],
    reply_path: ["data", "out"],
    session_path: null,
    reply_session_path: null,
    key_in: "header",
    key_header: "X-Key",
  };

  it("comes back unchanged when nothing is touched", () => {
    assert.deepEqual(readFormat(draftOf(saved), saved).format, saved);
  });

  it("takes a new reply when one is pasted", () => {
    const draft = { ...draftOf(saved), reply: '{"reply": "Hi"}' };
    assert.deepEqual(readFormat(draft, saved).format.reply_path, ["reply"]);
  });
});

it("a field is named the way a person would point at it", () => {
  assert.equal(fieldLabel({ path: ["choices", 0, "message", "content"], value: "Hi" }), "choices › message › content: “Hi”");
  assert.equal(fieldLabel({ path: [], value: "Hi" }), "The whole reply: “Hi”");
});
