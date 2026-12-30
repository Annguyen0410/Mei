/* Node harness for the extension's bridge helpers (Extensions/tab-window-bridge/bridge.js).
 *
 * Why a JS test in a Python repo: the popup's half of the bridge protocol is
 * JavaScript, and the bug worth catching is precisely "the two halves disagree"
 * (a pairing code the desktop accepts and the popup refuses, an envelope the
 * bridge answers with invalid_payload, a reply nobody can read). The pure
 * helpers are CommonJS-loadable for exactly this, next to zip.js.
 *
 * Run by tests/test_extension_bridge_js.py:
 *   node tests/js/bridge.test.js
 *   node tests/js/bridge.test.js --parse-codes '["MEI1|127.0.0.1|18444|tok"]'
 * No dependencies, no network: every request is a fake fetch.
 */
"use strict";

const path = require("path");

const bridge = require(path.join(__dirname, "..", "..", "Extensions", "tab-window-bridge", "bridge.js"));

const failures = [];
let checks = 0;

function test(name, fn) {
  try {
    fn();
    checks += 1;
  } catch (error) {
    failures.push(name + " → " + (error && (error.message || error)));
  }
}

async function testAsync(name, fn) {
  try {
    await fn();
    checks += 1;
  } catch (error) {
    failures.push(name + " → " + (error && (error.message || error)));
  }
}

/* --- pairing codes ------------------------------------------------------- */

test("a code in the desktop's own format parses", () => {
  const parsed = bridge.parsePairingCode("MEI1|192.168.1.7|18444|a1b2c3");
  if (parsed.host !== "192.168.1.7" || parsed.port !== 18444 || parsed.token !== "a1b2c3") {
    throw new Error("got " + JSON.stringify(parsed));
  }
});

test("surrounding whitespace and port boundaries are tolerated", () => {
  const padded = bridge.parsePairingCode("  MEI1|127.0.0.1|18444|tok\n");
  if (padded.port !== 18444) throw new Error("padded code did not parse: " + JSON.stringify(padded));
  if (bridge.parsePairingCode("MEI1|h|1|t").port !== 1) throw new Error("port 1 rejected");
  if (bridge.parsePairingCode("MEI1|h|65535|t").port !== 65535) throw new Error("port 65535 rejected");
});

test("a TLS MEI2 code carries a 43-char SPKI pin and selects https", () => {
  const pin = "A".repeat(43);
  const parsed = bridge.parsePairingCode(`MEI2|192.168.1.7|18444|tok|${pin}`);
  if (!parsed || parsed.pin !== pin || parsed.token !== "tok") throw new Error("MEI2 parse failed: " + JSON.stringify(parsed));
  const settings = bridge.normalizeSettings(parsed);
  if (bridge.origin(settings) !== "https://192.168.1.7:18444") throw new Error("MEI2 origin must be https: " + bridge.origin(settings));
  if (bridge.origin({ host: "127.0.0.1", port: 18444, pin: "short" }) !== "http://127.0.0.1:18444") {
    throw new Error("an invalid pin must not switch to https");
  }
  if (bridge.parsePairingCode(`MEI2|h|18444|t|${"A".repeat(42)}`) !== null) throw new Error("42-char pin accepted");
  if (bridge.parsePairingCode(`MEI2|h|18444|t|${"A".repeat(44)}`) !== null) throw new Error("44-char pin accepted");
  if (bridge.parsePairingCode(`MEI2|h|18444|t|${"A".repeat(42)}!`) !== null) throw new Error("bad pin alphabet accepted");
  if (bridge.parsePairingCode(`MEI1|h|18444|t|${pin}`) !== null) throw new Error("MEI1 with a pin accepted");
});

test("anything that is not a pairing code is refused", () => {
  const bad = [
    "",
    "not-a-code",
    "mei1|h|18444|t", // prefix is case-sensitive
    "MEI2|h|18444|t",
    "MEI2|h|18444|t|" + "A".repeat(43) + "|extra",
    "MEI1|h|18444",
    "MEI1||18444|t", // no host
    "MEI1|h|18444|", // no token
    "MEI1|h|18444|t|extra",
    "MEI1|h|notaport|t",
    "MEI1|h|0|t", // outside the real TCP range
    "MEI1|h|65536|t",
    "MEI1|127.0.0.1/x|18444|t",
    "MEI1|has space|18444|t",
    "MEI1|user@host|18444|t",
    "MEI1|host?redirect=evil|18444|t",
    "MEI1|host:123|18444|t",
    "MEI1|host|١٢٣|t",
    null,
    undefined,
    42,
    {},
  ];
  bad.forEach((code) => {
    if (bridge.parsePairingCode(code) !== null) {
      throw new Error("accepted a code it should refuse: " + JSON.stringify(code));
    }
  });
});

test("a 512-character token is still a code, a longer one is not", () => {
  const long = "t".repeat(512);
  if (!bridge.parsePairingCode(`MEI1|h|18444|${long}`)) throw new Error("512-char token refused");
  if (bridge.parsePairingCode(`MEI1|h|18444|${long}t`) !== null) throw new Error("513-char token accepted");
});

test("loopback hosts are recognised (including the LAN code the QR carries)", () => {
  ["127.0.0.1", "localhost", "::1", "[::1]", "LOCALHOST"].forEach((host) => {
    if (!bridge.isLoopbackHost(host)) throw new Error(host + " should be loopback");
  });
  ["192.168.1.7", "0.0.0.0", "10.0.0.2", ""].forEach((host) => {
    if (bridge.isLoopbackHost(host)) throw new Error(host + " should not be loopback");
  });
});

/* --- settings / URLs ----------------------------------------------------- */

test("settings fall back to the desktop defaults and stay URL-safe", () => {
  const defaults = bridge.normalizeSettings(null);
  if (defaults.host !== "127.0.0.1" || defaults.port !== 18444 || defaults.token !== "") {
    throw new Error("unexpected defaults " + JSON.stringify(defaults));
  }
  const stored = bridge.normalizeSettings({ host: "192.168.1.7", port: "9000", token: "  tok  " });
  if (stored.host !== "192.168.1.7" || stored.port !== 9000 || stored.token !== "tok") {
    throw new Error("unexpected settings " + JSON.stringify(stored));
  }
  [0, 70000, "x", null, undefined, -1].forEach((port) => {
    const fixed = bridge.normalizeSettings({ port });
    if (fixed.port !== 18444) throw new Error("port " + String(port) + " should fall back to 18444");
  });
  ["127.0.0.1/x", "has space", "pipe|host", ""].forEach((host) => {
    const fixed = bridge.normalizeSettings({ host });
    if (fixed.host !== "127.0.0.1") throw new Error("host " + host + " should fall back to loopback");
  });
  if (bridge.isConfigured({})) throw new Error("a token-less setting is not configured");
  if (!bridge.isConfigured({ token: "tok" })) throw new Error("a token means configured");
});

test("URLs point at the bridge endpoints the desktop serves", () => {
  const settings = { host: "127.0.0.1", port: 18444, token: "tok" };
  if (bridge.origin(settings) !== "http://127.0.0.1:18444") throw new Error("bad origin");
  if (bridge.ingestUrl(settings) !== "http://127.0.0.1:18444/api/mobile/ingest") throw new Error("bad ingest url");
  if (bridge.pingUrl(settings) !== "http://127.0.0.1:18444/api/mobile/ping") throw new Error("bad ping url");
  if (bridge.origin({ host: "::1", port: 18444 }) !== "http://[::1]:18444") throw new Error("IPv6 must be bracketed");
});

/* --- payloads ------------------------------------------------------------ */

test("an envelope carries the action, a source tag and a payload object", () => {
  const env = bridge.envelope("save_page", { url: "https://x/y" });
  if (env.action !== "save_page") throw new Error("bad action");
  if (env.source !== bridge.SOURCE) throw new Error("bad source");
  if (env.payload.url !== "https://x/y") throw new Error("payload lost");
  const bare = bridge.envelope("save_page");
  if (typeof bare.payload !== "object" || bare.payload === null) throw new Error("payload must default to an object");
  if (bridge.envelope("").action !== "") throw new Error("a missing action must stay missing for the bridge to refuse");
});

test("a tab becomes a save_page payload with a title fallback", () => {
  const tab = { url: "https://x/y", title: "  Krebs  " };
  const payload = bridge.tabPayload(tab);
  if (payload.title !== "Krebs") throw new Error("title should be trimmed: " + payload.title);
  const untitled = bridge.tabPayload({ url: "https://x/y" });
  if (untitled.title !== "https://x/y") throw new Error("an untitled tab should fall back to its URL");
  const empty = bridge.tabPayload({});
  if (empty.url !== "" || empty.title !== "") throw new Error("a tabless call should send empty strings");
  const withSummary = bridge.tabPayload(tab, { summary: "note to self", source_app: "" });
  if (withSummary.summary !== "note to self") throw new Error("extra fields should be merged");
  if ("source_app" in withSummary) throw new Error("empty extra fields should be dropped");
});

test("tags are cleaned, deduped and bounded", () => {
  const tags = bridge.splitTags("networking, #ôn thi, Networking , , phân trang");
  if (tags.join("|") !== "networking|ôn thi|phân trang") throw new Error("got " + tags.join("|"));
  const fromArray = bridge.splitTags(["graphs", "  #graphs  ", "week 2"]);
  if (fromArray.join("|") !== "graphs|week 2") throw new Error("got " + fromArray.join("|"));
  const many = bridge.splitTags(Array.from({ length: 30 }, (unused, i) => "tag" + i));
  if (many.length !== 12) throw new Error("expected 12 tags, got " + many.length);
  const long = bridge.splitTags(["x".repeat(80)]);
  if (long[0].length !== 48) throw new Error("expected a 48-character tag, got " + long[0].length);
  if (bridge.splitTags("").length !== 0) throw new Error("empty tags should stay empty");
  if (bridge.splitTags(["###"]).length !== 0) throw new Error("a bare hash is not a tag");
});

test("a selection becomes the payload save_selection expects", () => {
  const note = bridge.selectionPayload({ text: "citrate", url: "https://x/y", title: "Krebs", tags: "ôn thi" });
  if (note.as !== "note") throw new Error("default mode should be a note");
  if (note.title !== "Krebs" || note.url !== "https://x/y") throw new Error("source lost");
  if (note.tags.join("|") !== "ôn thi") throw new Error("tags lost");
  if ("front" in note) throw new Error("only a card has a front");

  const card = bridge.selectionPayload({ text: "7", mode: "card", title: "OSI layers" });
  if (card.front !== "OSI layers") throw new Error("a card front should default to the page title");
  const explicitFront = bridge.selectionPayload({ text: "7", mode: "card", title: "OSI", front: "How many layers?" });
  if (explicitFront.front !== "How many layers?") throw new Error("an explicit front was ignored");

  const page = bridge.selectionPayload({ text: "x", mode: "saved_page", url: "https://x/y" });
  if (page.as !== "saved_page") throw new Error("saved_page mode lost");

  const weird = bridge.selectionPayload({ text: "x", mode: "delete_everything" });
  if (weird.as !== "note") throw new Error("an unknown mode must fall back to note, never to a new verb");
  const empty = bridge.selectionPayload({});
  if (empty.text !== "" || empty.as !== "note") throw new Error("an empty selection is still sent for the bridge to refuse");
  if (empty.title !== "Selection") throw new Error("an untitled selection needs a name");
  const categorised = bridge.selectionPayload({ text: "x", category: "Study" });
  if (categorised.category !== "Study") throw new Error("an explicit category was lost");
});

/* --- replies ------------------------------------------------------------- */

test("replies become one readable sentence, ok or not", () => {
  const tab = bridge.replyMessage({ ok: true, action: "save_page", result: { url: "https://x/y" } });
  if (!tab.includes("https://x/y")) throw new Error("got " + tab);
  const card = bridge.replyMessage({ ok: true, action: "save_selection", result: { card_id: "c1", front: "OSI" } });
  if (!card.includes("OSI")) throw new Error("got " + card);
  const note = bridge.replyMessage({ ok: true, action: "save_selection", result: { note_id: "n1", category: "Clippings" } });
  if (!note.includes("Clippings")) throw new Error("got " + note);
  const refused = bridge.replyMessage({ ok: false, error: { code: "unauthorized", message: "Invalid or missing token" } });
  if (refused !== "Invalid or missing token") throw new Error("got " + refused);
  const codeless = bridge.replyMessage({ ok: false, error: { code: "invalid_payload" } });
  if (codeless !== "invalid_payload") throw new Error("got " + codeless);
  if (!bridge.replyMessage(null).length) throw new Error("a null body still needs a sentence");
  if (bridge.replyMessage({ ok: true }).length === 0) throw new Error("an ok body needs a sentence");
});

test("the capability line mentions the version, the mode, and a missing action", () => {
  const full = bridge.capabilitiesLine({ version: "1.0.0.0", mode: "local", capabilities: ["save_page", "save_selection"] });
  if (!full.includes("1.0.0.0") || !full.includes("this device only")) throw new Error("got " + full);
  if (full.includes("does not support")) throw new Error("a capable bridge must not be warned about");
  const old = bridge.capabilitiesLine({ version: "0.7.1.0", mode: "lan", capabilities: ["save_page"] });
  if (!old.includes("LAN") || !old.includes("does not support sending selections")) throw new Error("got " + old);
});

/* --- offline queue ------------------------------------------------------- */

test("offline queue keeps order, bounds its size and survives junk entries", () => {
  let queue = [];
  for (let i = 0; i < bridge.QUEUE_MAX_ITEMS + 5; i += 1) {
    queue = bridge.enqueueItem(queue, "save_page", { url: "https://x/" + i }, 1000 + i);
  }
  if (queue.length !== bridge.QUEUE_MAX_ITEMS) throw new Error("queue not bounded: " + queue.length);
  if (queue[0].payload.url !== "https://x/5") throw new Error("oldest items should be dropped first");
  const unchanged = bridge.enqueueItem(queue, "   ", { url: "https://x/y" }, 1);
  if (unchanged.length !== queue.length) throw new Error("empty action must not be queued");
  const first = bridge.dequeueItem(queue);
  if (!first.item || first.item.action !== "save_page" || first.rest.length !== queue.length - 1) {
    throw new Error("dequeue did not return the oldest item");
  }
  const empty = bridge.dequeueItem([]);
  if (empty.item !== null || empty.rest.length !== 0) throw new Error("empty queue should return no item");
  const junk = bridge.dequeueItem([{ payload: {} }, null]);
  if (junk.item !== null || junk.rest.length !== 1) throw new Error("malformed head should be dropped");
});

/* --- parity with the desktop contract ------------------------------------ */

test("every write carries the replay pair the desktop records", () => {
  const headers = bridge.replayHeaders({ now: 1700000000123, nonce: "abcdefghijklmnop" });
  if (headers[bridge.REPLAY_TIMESTAMP_HEADER] !== "1700000000") {
    throw new Error("timestamp must be epoch seconds: " + headers[bridge.REPLAY_TIMESTAMP_HEADER]);
  }
  if (headers[bridge.REPLAY_NONCE_HEADER] !== "abcdefghijklmnop") throw new Error("nonce lost");
  if (bridge.isValidNonce("short") || bridge.isValidNonce("has space here!")) throw new Error("the nonce bounds are too loose");
  const generated = bridge.replayHeaders({});
  if (!bridge.isValidNonce(generated[bridge.REPLAY_NONCE_HEADER])) {
    throw new Error("a generated nonce must be inside the desktop alphabet: " + generated[bridge.REPLAY_NONCE_HEADER]);
  }
  const replaced = bridge.replayHeaders({ nonce: "nope" });
  if (!bridge.isValidNonce(replaced[bridge.REPLAY_NONCE_HEADER])) throw new Error("an unusable nonce must be replaced");
  const merged = bridge.withReplay({ Authorization: "Bearer t" }, { now: 1700000000000, nonce: "abcdefghijklmnop" });
  if (merged.Authorization !== "Bearer t") throw new Error("the other headers must survive");
  if (!bridge.isValidNonce(merged[bridge.REPLAY_NONCE_HEADER])) throw new Error("withReplay dropped the nonce");
});

test("capabilities and today URLs match the routes the desktop serves", () => {
  const settings = { host: "127.0.0.1", port: 18444, token: "tok" };
  if (bridge.capabilitiesUrl(settings) !== "http://127.0.0.1:18444/api/mobile/capabilities") {
    throw new Error("bad capabilities url: " + bridge.capabilitiesUrl(settings));
  }
  if (bridge.todayUrl(settings) !== "http://127.0.0.1:18444/api/mobile/today") {
    throw new Error("bad today url: " + bridge.todayUrl(settings));
  }
  if (bridge.todayUrl(settings, "2026-11-14") !== "http://127.0.0.1:18444/api/mobile/today?day=2026-11-14") {
    throw new Error("a real day should be passed through");
  }
  ["", "today", "2026-13", "2026-11-14T10:00", "14/11/2026"].forEach((day) => {
    if (bridge.todayUrl(settings, day).includes("?")) throw new Error("junk day sent on: " + day);
  });
});

test("capabilities are read from either endpoint and drive the gate", () => {
  if (!bridge.supports({ capabilities: ["save_page"] }, "save_page")) throw new Error("ping shape not read");
  if (!bridge.supports({ actions: ["save_selection"] }, "save_selection")) throw new Error("capabilities shape not read");
  if (bridge.supports({}, "save_page")) throw new Error("an unknown bridge supports nothing");
  if (bridge.actionsOf(null).length !== 0) throw new Error("a null body has no actions");
  const missing = bridge.missingActions({ actions: ["save_page"] });
  if (missing.join("|") !== "save_selection") throw new Error("got " + missing.join("|"));
  const line = bridge.capabilitiesLine({ version: "1.0.3.0", protocol_version: 1, capabilities: ["save_page", "save_selection"] });
  if (!line.includes("protocol 1")) throw new Error("the protocol version should be visible: " + line);
});

test("replies cover every action the desktop actually runs", () => {
  const page = bridge.describeReply({ action: "save_page", result: { url: "https://x/y" } });
  if (!page.includes("https://x/y")) throw new Error("got " + page);
  const task = bridge.describeReply({ action: "create_task", result: { task_id: "t1", bucket: "Inbox" } });
  if (!task.includes("Inbox")) throw new Error("got " + task);
  const batch = bridge.describeReply({ action: "import_tabs_batch", result: { tab_count: 12 } });
  if (!batch.includes("12")) throw new Error("got " + batch);
  const opening = bridge.describeReply({ action: "open_app", result: { url: "https://x/app" } });
  if (!opening.includes("https://x/app")) throw new Error("got " + opening);
  const upload = bridge.describeReply({ action: "upload_file", result: { path: "files/Inbox/a.png" } });
  if (!upload.includes("files/Inbox/a.png")) throw new Error("got " + upload);
  const library = bridge.describeReply({ action: "append_to_library", result: { note_id: "n1", category: "Mobile/Captures" } });
  if (!library.includes("Mobile/Captures")) throw new Error("got " + library);
});

/* --- talking to the bridge (fake fetch, real logic) ----------------------- */

function jsonResponse(status, body) {
  return { status, text: () => Promise.resolve(typeof body === "string" ? body : JSON.stringify(body)) };
}

function recordingFetch(response, log) {
  return (url, options) => {
    log.push({ url, options });
    return Promise.resolve(response);
  };
}

async function run() {
  await testAsync("without a token nothing is sent and the message says so", async () => {
    const log = [];
    const reply = await bridge.post({}, "save_page", { url: "https://x/y" }, recordingFetch(jsonResponse(200, {}), log));
    if (reply.ok) throw new Error("a token-less call must not succeed");
    if (!reply.message.includes("not paired")) throw new Error("got " + reply.message);
    if (log.length) throw new Error("no request should have been made");
  });

  await testAsync("a request goes to /api/mobile/ingest with the token and the envelope", async () => {
    const log = [];
    const reply = await bridge.post(
      { host: "127.0.0.1", port: 18444, token: "tok" },
      "save_page",
      { url: "https://x/y", title: "Krebs" },
      recordingFetch(jsonResponse(200, { ok: true, action: "save_page", result: { url: "https://x/y" } }), log)
    );
    if (!reply.ok || reply.status !== 200) throw new Error("expected success, got " + JSON.stringify(reply));
    if (!reply.message.includes("https://x/y")) throw new Error("got " + reply.message);
    if (log.length !== 1) throw new Error("expected exactly one request");
    const sent = log[0];
    if (sent.url !== "http://127.0.0.1:18444/api/mobile/ingest") throw new Error("wrong url " + sent.url);
    if (sent.options.method !== "POST") throw new Error("wrong method");
    if (sent.options.headers.Authorization !== "Bearer tok") throw new Error("missing bearer token");
    if (!String(sent.options.headers["Content-Type"]).includes("application/json")) throw new Error("wrong content type");
    const body = JSON.parse(sent.options.body);
    if (body.action !== "save_page" || body.source !== bridge.SOURCE || body.payload.title !== "Krebs") {
      throw new Error("wrong envelope " + sent.options.body);
    }
  });

  await testAsync("a 401 from the bridge is reported as a sentence, not an exception", async () => {
    const reply = await bridge.post(
      { token: "stale" },
      "save_page",
      { url: "https://x/y" },
      () => Promise.resolve(jsonResponse(401, { ok: false, error: { code: "unauthorized", message: "Invalid or missing token" } }))
    );
    if (reply.ok || reply.status !== 401) throw new Error("expected a 401 result");
    if (reply.message !== "Invalid or missing token") throw new Error("got " + reply.message);
  });

  await testAsync("a reply that is not JSON is reported instead of crashing the popup", async () => {
    const reply = await bridge.post({ token: "tok" }, "save_page", { url: "u" }, () => Promise.resolve(jsonResponse(200, "<html>nope</html>")));
    if (reply.ok) throw new Error("an unreadable body must not look like success");
    if (!reply.message.includes("HTTP 200")) throw new Error("got " + reply.message);
  });

  await testAsync("a dead bridge and a sync-throwing fetch both end as guidance", async () => {
    const dead = await bridge.post({ token: "tok" }, "save_page", { url: "u" }, () => Promise.reject(new Error("Failed to fetch")));
    if (dead.status !== 0 || dead.ok) throw new Error("a dead bridge must be status 0");
    if (!dead.message.includes("http://127.0.0.1:18444") || !dead.message.includes("Mobile bridge")) {
      throw new Error("the message should name the address and the switch: " + dead.message);
    }
    const thrown = await bridge.post({ token: "tok" }, "save_page", { url: "u" }, () => {
      throw new Error("sync boom");
    });
    if (thrown.status !== 0 || !thrown.message.includes("sync boom")) throw new Error("got " + JSON.stringify(thrown));
  });

  await testAsync("a hung bridge times out into a sentence instead of hanging the popup", async () => {
    const hang = (url, options) =>
      new Promise((resolve, reject) => {
        if (options.signal) {
          options.signal.addEventListener("abort", () => {
            const error = new Error("aborted");
            error.name = "AbortError";
            reject(error);
          });
        }
      });
    const reply = await bridge.requestJson(
      { token: "tok" },
      "http://127.0.0.1:18444/api/mobile/ping",
      { method: "GET" },
      hang,
      40
    );
    if (reply.status !== 0) throw new Error("a timeout must be status 0");
    if (!reply.message.includes("did not respond")) throw new Error("got " + reply.message);
  });

  await testAsync("a stalled or failed response body never hangs or rejects", async () => {
    const settings = { token: "tok" };
    const hung = await bridge.requestJson(settings, bridge.pingUrl(settings), {}, () => Promise.resolve({
      status: 200, text: () => new Promise(() => {}),
    }), 30);
    if (hung.ok || !hung.message.includes("did not respond")) throw new Error("body deadline missing");
    const failed = await bridge.requestJson(settings, bridge.pingUrl(settings), {}, () => Promise.resolve({
      status: 200, text: () => Promise.reject(new Error("body failed")),
    }), 30);
    if (failed.ok || !failed.message.includes("body failed")) throw new Error("body rejection escaped");
  });

  await testAsync("ping reports the desktop version, mode and capabilities", async () => {
    const log = [];
    const reply = await bridge.ping(
      { token: "tok" },
      recordingFetch(jsonResponse(200, { ok: true, version: "1.0.0.0", mode: "local", capabilities: ["save_page", "save_selection"] }), log)
    );
    if (!reply.ok) throw new Error("ping should succeed");
    if (log[0].url !== "http://127.0.0.1:18444/api/mobile/ping") throw new Error("wrong url " + log[0].url);
    if (log[0].options.method !== "GET") throw new Error("ping must be a GET");
    if (log[0].options.headers.Authorization !== "Bearer tok") throw new Error("ping must carry the token");
    const line = bridge.capabilitiesLine(reply.body);
    if (!line.includes("1.0.0.0")) throw new Error("got " + line);
  });

  await testAsync("capabilities() and today() ask the desktop, token in hand", async () => {
    const log = [];
    const caps = await bridge.capabilities(
      { token: "tok" },
      recordingFetch(jsonResponse(200, { ok: true, protocol_version: 1, actions: ["save_page", "save_selection"] }), log)
    );
    if (!caps.ok) throw new Error("capabilities should succeed");
    if (log[0].url !== "http://127.0.0.1:18444/api/mobile/capabilities") throw new Error("wrong url " + log[0].url);
    if (log[0].options.method !== "GET") throw new Error("capabilities must be a GET");
    if (log[0].options.headers.Authorization !== "Bearer tok") throw new Error("missing token");
    if (!bridge.supports(caps.body, "save_selection")) throw new Error("actions not readable");

    const deskLog = [];
    const desk = await bridge.today(
      { token: "tok" },
      "2026-11-14",
      recordingFetch(jsonResponse(200, { ok: true, headline: "x" }), deskLog)
    );
    if (!desk.ok) throw new Error("today should succeed");
    if (deskLog[0].url !== "http://127.0.0.1:18444/api/mobile/today?day=2026-11-14") {
      throw new Error("wrong today url " + deskLog[0].url);
    }
  });

  test("quick-send payloads match the desktop v1.5 actions", () => {
    const reading = bridge.readingListPayload({ url: "https://x/a", title: "A" }, { summary: "sum" });
    if (reading.url !== "https://x/a" || reading.summary !== "sum") throw new Error("reading payload lost");

    const bookmark = bridge.bookmarkPayload({ url: "https://x/b" });
    if (bookmark.url !== "https://x/b" || bookmark.title !== "https://x/b") {
      throw new Error("bookmark title should fall back to the url");
    }
    const task = bridge.taskPayload({ url: "https://x/c", title: "Read C" }, { notes: "extra" });
    if (task.title !== "Read C" || task.bucket !== "Inbox" || task.notes !== "extra") {
      throw new Error("task payload lost");
    }
    const taskDefaultNotes = bridge.taskPayload({ url: "https://x/c" });
    if (taskDefaultNotes.notes !== "https://x/c") throw new Error("task notes should carry the page url");
    if (taskDefaultNotes.title !== "https://x/c") throw new Error("task title should fall back to the url");

    const hi = bridge.highlightPayload({
      text: "quote",
      url: "https://x/h",
      title: "H",
      color: "green",
      tags: "study, biology",
    });
    if (hi.text !== "quote" || hi.color !== "green" || hi.tags.join("|") !== "study|biology") {
      throw new Error("highlight payload lost");
    }
    if ("as" in hi) throw new Error("save_highlight takes no as field");
    const badColor = bridge.highlightPayload({ text: "q", color: "neon" });
    if (badColor.color !== "yellow") throw new Error("unknown highlight color must default to yellow");

    const selectedHighlight = bridge.selectionPayload({ text: "q", mode: "highlight", color: "blue" });
    if (selectedHighlight.as !== "highlight" || selectedHighlight.color !== "blue") {
      throw new Error("selection highlight mode lost");
    }
  });

  test("replies explain the v1.5 quick actions", () => {
    const reading = bridge.describeReply({ action: "save_reading_list", result: { title: "Read me" } });
    if (!reading.includes("Read me")) throw new Error("got " + reading);
    const highlight = bridge.describeReply({ action: "save_highlight", result: { color: "green", url: "https://x" } });
    if (!highlight.includes("green") || !highlight.includes("https://x")) throw new Error("got " + highlight);
    const bookmark = bridge.describeReply({ action: "create_bookmark", result: { url: "https://x", created: true } });
    if (!bookmark.includes("https://x")) throw new Error("got " + bookmark);
    const duplicate = bridge.describeReply({
      action: "create_bookmark",
      result: { url: "https://x", created: false },
    });
    if (!duplicate.toLowerCase().includes("already")) throw new Error("got " + duplicate);
    const selectionHighlight = bridge.describeReply({
      action: "save_selection",
      result: { highlight_id: "h1", color: "blue" },
    });
    if (!selectionHighlight.toLowerCase().includes("highlight")) throw new Error("got " + selectionHighlight);
  });

  await testAsync("an ingest request carries the replay pair alongside the token", async () => {
    const log = [];
    const reply = await bridge.post(
      { token: "tok" },
      "save_page",
      { url: "u" },
      recordingFetch(jsonResponse(200, { ok: true, action: "save_page", result: { url: "u" } }), log)
    );
    if (!reply.ok) throw new Error("expected success");
    const headers = log[0].options.headers;
    if (!bridge.isValidNonce(headers[bridge.REPLAY_NONCE_HEADER])) {
      throw new Error("no usable nonce sent: " + JSON.stringify(headers));
    }
    const stamp = Number(headers[bridge.REPLAY_TIMESTAMP_HEADER]);
    if (!(stamp > 1000000000) || Math.abs(stamp - Math.floor(Date.now() / 1000)) > 5) {
      throw new Error("timestamp is not current epoch seconds: " + stamp);
    }
  });

  if (failures.length) {
    failures.forEach((line) => console.error("  ✗ " + line));
    console.log(`bridge.js: ${checks} passed, ${failures.length} failed`);
    process.exitCode = 1;
    return;
  }
  console.log(`bridge.js: ${checks} checks passed`);
}

/* Used by tests/test_extension_bridge_js.py to compare this parser against the
 * desktop's parse_pairing_code on the exact same strings. */
function parseCodesMode(payload) {
  const codes = JSON.parse(payload);
  const out = codes.map((code) => {
    const parsed = bridge.parsePairingCode(code);
    if (!parsed) return null;
    const row = { host: parsed.host, port: String(parsed.port), token: parsed.token };
    if (parsed.pin) row.pin = parsed.pin;
    return row;
  });
  process.stdout.write(JSON.stringify(out));
}

const args = process.argv.slice(2);
if (args[0] === "--parse-codes") {
  parseCodesMode(args[1]);
} else {
  run().catch((error) => {
    console.error("bridge.js: harness failed → " + (error && error.stack));
    process.exitCode = 1;
  });
}

