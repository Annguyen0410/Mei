/* MV3 service worker: right-click actions and keyboard shortcuts that send the
 * current page or selection to Mei without opening the popup.
 *
 * It reuses bridge.js (imported below) so pairing settings, payload shapes and
 * replay headers stay identical to the popup. Only the extension settings in
 * chrome.storage.local are read; no page content is ever stored here. */
importScripts("bridge.js");

const BRIDGE_KEY = "meiBridgeSettings";
const QUEUE_KEY = "meiBridgeQueue";

const MENU_SAVE_PAGE = "mei-save-reading-list";
const MENU_BOOKMARK = "mei-bookmark-page";
const MENU_TASK = "mei-task-from-page";
const MENU_SELECTION = "mei-save-selection";
const MENU_HIGHLIGHT = "mei-highlight-selection";

async function loadBridgeSettings() {
  const data = await chrome.storage.local.get([BRIDGE_KEY]);
  const settings = MeiBridge.normalizeSettings(data[BRIDGE_KEY] || null);
  if (!settings.token) throw new Error("Mei is not paired yet — open the extension popup and connect.");
  return settings;
}

function isHttpUrl(value) {
  return /^https?:/i.test(String(value || "").trim());
}

function flashBadge(tabId, ok) {
  if (!chrome.action || !tabId) return;
  try {
    chrome.action.setBadgeText({ tabId, text: ok ? "✓" : "!" });
    chrome.action.setBadgeBackgroundColor({ tabId, color: ok ? "#16a34a" : "#dc2626" });
    setTimeout(() => {
      chrome.action.setBadgeText({ tabId, text: "" }).catch(() => {});
    }, 4000);
  } catch (error) {
    console.warn("Could not update the Mei Bridge badge.", error);
  }
}

async function postToMei(action, payload) {
  const settings = await loadBridgeSettings();
  return MeiBridge.post(settings, action, payload, (url, init) => fetch(url, init));
}

async function actionSupported(settings, action) {
  const caps = await MeiBridge.capabilities(settings, (url, init) => fetch(url, init));
  if (!caps.ok || !caps.body) return true;
  return MeiBridge.supports(caps.body, action);
}

async function postWithFallback(primaryAction, fallbackAction, payload) {
  const settings = await loadBridgeSettings();
  if (fallbackAction && !(await actionSupported(settings, primaryAction))) {
    if (await actionSupported(settings, fallbackAction)) {
      return MeiBridge.post(settings, fallbackAction, payload, (url, init) => fetch(url, init));
    }
  }
  return MeiBridge.post(settings, primaryAction, payload, (url, init) => fetch(url, init));
}

async function activeWebTab() {
  const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  const tab = tabs && tabs[0];
  if (!tab || !isHttpUrl(tab.url)) throw new Error("The current tab is not an HTTP/HTTPS page.");
  return tab;
}

async function selectionFromTab(tabId) {
  if (!chrome.scripting || !chrome.scripting.executeScript) return "";
  try {
    const frames = await chrome.scripting.executeScript({
      target: { tabId },
      func: () => String(window.getSelection ? window.getSelection().toString() : ""),
    });
    const first = Array.isArray(frames) ? frames[0] : null;
    return first && typeof first.result === "string" ? first.result : "";
  } catch (error) {
    console.warn("Could not read the page selection.", error);
    return "";
  }
}

async function loadQueue() {
  try {
    const data = await chrome.storage.local.get([QUEUE_KEY]);
    return Array.isArray(data[QUEUE_KEY]) ? data[QUEUE_KEY] : [];
  } catch (error) {
    return [];
  }
}

async function saveQueue(queue) {
  try {
    await chrome.storage.local.set({ [QUEUE_KEY]: queue });
  } catch (error) {
    console.warn("Mei Bridge: could not persist the offline queue.", error);
  }
}

async function enqueueFailed(action, payload) {
  const queue = MeiBridge.enqueueItem(await loadQueue(), action, payload);
  await saveQueue(queue);
  return queue.length;
}

/* Retry queued actions in order. A network failure stops the drain and keeps
 * the item at the front; any desktop response (success or a validation error)
 * removes it, because retrying a rejected payload forever would never succeed. */
async function flushQueue() {
  let settings;
  try {
    settings = await loadBridgeSettings();
  } catch (error) {
    return 0;
  }
  let delivered = 0;
  let queue = await loadQueue();
  while (queue.length) {
    const next = MeiBridge.dequeueItem(queue);
    if (!next.item) {
      queue = next.rest;
      await saveQueue(queue);
      continue;
    }
    const reply = await MeiBridge.post(settings, next.item.action, next.item.payload, (url, init) =>
      fetch(url, init)
    );
    if (!reply || reply.status === 0) {
      await saveQueue(queue);
      break;
    }
    if (reply.ok) delivered += 1;
    queue = next.rest;
    await saveQueue(queue);
  }
  return delivered;
}

async function handle(action, payload, tabId) {
  try {
    await flushQueue().catch(() => {});
    const reply = await postToMei(action, payload);
    if (reply && reply.status === 0) await enqueueFailed(action, payload);
    flashBadge(tabId, reply.ok);
    if (!reply.ok) console.warn("Mei Bridge:", reply.message);
    return reply;
  } catch (error) {
    flashBadge(tabId, false);
    console.warn("Mei Bridge:", error && error.message ? error.message : error);
    return null;
  }
}

async function handleWithFallback(primaryAction, fallbackAction, payload, tabId) {
  try {
    await flushQueue().catch(() => {});
    const reply = await postWithFallback(primaryAction, fallbackAction, payload);
    if (reply && reply.status === 0) await enqueueFailed(primaryAction, payload);
    flashBadge(tabId, reply.ok);
    if (!reply.ok) console.warn("Mei Bridge:", reply.message);
    return reply;
  } catch (error) {
    flashBadge(tabId, false);
    console.warn("Mei Bridge:", error && error.message ? error.message : error);
    return null;
  }
}

function ensureMenus() {
  if (!chrome.contextMenus) return;
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_SAVE_PAGE,
      title: "Save to Mei reading list",
      contexts: ["page", "link"],
    });
    chrome.contextMenus.create({
      id: MENU_BOOKMARK,
      title: "Bookmark in Mei",
      contexts: ["page", "link"],
    });
    chrome.contextMenus.create({
      id: MENU_TASK,
      title: "Create task in Mei",
      contexts: ["page", "selection", "link"],
    });
    chrome.contextMenus.create({
      id: MENU_SELECTION,
      title: "Save selection to Mei (note)",
      contexts: ["selection"],
    });
    chrome.contextMenus.create({
      id: MENU_HIGHLIGHT,
      title: "Save selection as highlight in Mei",
      contexts: ["selection"],
    });
  });
}

if (chrome.runtime && chrome.runtime.onInstalled) {
  chrome.runtime.onInstalled.addListener(() => {
    ensureMenus();
    flushQueue().catch(() => {});
  });
}
if (chrome.runtime && chrome.runtime.onStartup) {
  chrome.runtime.onStartup.addListener(() => {
    ensureMenus();
    flushQueue().catch(() => {});
  });
}

if (chrome.contextMenus && chrome.contextMenus.onClicked) {
  chrome.contextMenus.onClicked.addListener(async (info, tab) => {
    const pageUrl = info.pageUrl || (tab && tab.url) || "";
    const pageTitle = (tab && tab.title) || pageUrl;
    const linkUrl = typeof info.linkUrl === "string" && isHttpUrl(info.linkUrl) ? info.linkUrl : "";
    const tabId = tab && tab.id;

    if (info.menuItemId === MENU_SAVE_PAGE) {
      const url = linkUrl || pageUrl;
      if (!isHttpUrl(url)) return;
      const payload = MeiBridge.readingListPayload({ url, title: linkUrl ? linkUrl : pageTitle });
      await handleWithFallback("save_reading_list", "save_page", payload, tabId);
      return;
    }
    if (info.menuItemId === MENU_BOOKMARK) {
      const url = linkUrl || pageUrl;
      if (!isHttpUrl(url)) return;
      const payload = MeiBridge.bookmarkPayload({ url, title: linkUrl ? linkUrl : pageTitle });
      await handle("create_bookmark", payload, tabId);
      return;
    }
    if (info.menuItemId === MENU_TASK) {
      if (!isHttpUrl(pageUrl)) return;
      const selected = String(info.selectionText || "").trim();
      const notes = selected ? selected + "\n\n" + pageUrl : pageUrl;
      const payload = MeiBridge.taskPayload({ url: pageUrl, title: pageTitle }, { notes });
      await handle("create_task", payload, tabId);
      return;
    }
    if (info.menuItemId === MENU_SELECTION || info.menuItemId === MENU_HIGHLIGHT) {
      if (!isHttpUrl(pageUrl)) return;
      let selected = String(info.selectionText || "").trim();
      if (!selected && tabId) selected = (await selectionFromTab(tabId)).trim();
      if (!selected) return;
      if (info.menuItemId === MENU_HIGHLIGHT) {
        const payload = MeiBridge.highlightPayload({ text: selected, url: pageUrl, title: pageTitle });
        await handle("save_highlight", payload, tabId);
      } else {
        const payload = MeiBridge.selectionPayload({
          text: selected,
          url: pageUrl,
          title: pageTitle,
          mode: "note",
        });
        await handle("save_selection", payload, tabId);
      }
    }
  });
}

if (chrome.commands && chrome.commands.onCommand) {
  chrome.commands.onCommand.addListener(async (command) => {
    let tab = null;
    try {
      tab = await activeWebTab();
    } catch (error) {
      console.warn("Mei Bridge:", error.message);
      return;
    }
    const tabId = tab.id;
    const title = tab.title || tab.url;

    if (command === "save-page-to-mei") {
      const payload = MeiBridge.readingListPayload(tab);
      await handleWithFallback("save_reading_list", "save_page", payload, tabId);
      return;
    }
    if (command === "save-selection-to-mei") {
      const text = (await selectionFromTab(tabId)).trim();
      if (!text) {
        flashBadge(tabId, false);
        return;
      }
      const payload = MeiBridge.highlightPayload({ text, url: tab.url, title });
      await handle("save_highlight", payload, tabId);
      return;
    }
    if (command === "create-task-from-page") {
      const selected = (await selectionFromTab(tabId)).trim();
      const notes = selected ? selected + "\n\n" + tab.url : tab.url;
      const payload = MeiBridge.taskPayload(tab, { notes });
      await handle("create_task", payload, tabId);
    }
  });
}
