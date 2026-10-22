/* Companion service client. Without a companion, the browser preview replays recorded results. */
"use strict";

const VoxApi = (() => {
  const BASE = "http://localhost:47890";
  let online = false;
  let token = "";

  async function request(method, path, body) {
    let response;
    try {
      response = await fetch(BASE + path, {
        method,
        headers: { "Content-Type": "application/json", "X-Voxfix-Token": token },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      online = false;
      throw new Error("The companion is not running. Start it with: python -m companion");
    }
    const data = await response.json().catch(() => ({}));
    if (response.ok) return data;
    if (response.status === 401) {
      online = false;
      throw new Error(
        VoxHost.isPremiere
          ? "The companion refused the panel. Restart the companion, then click Offline."
          : "Open the preview link the companion prints, so the page gets its token."
      );
    }
    const detail = data.detail;
    throw new Error(
      Array.isArray(detail)
        ? detail.map((d) => `${d.loc.slice(1).join(".")}: ${d.msg}`).join("; ")
        : detail || `The companion returned HTTP ${response.status}`
    );
  }

  /** Check the service and the token. Returns the health report, or null when offline. */
  async function connect() {
    online = false;
    try {
      const health = await (await fetch(`${BASE}/health`)).json();
      token = (await VoxHost.call("readToken")).token;
      await request("GET", "/glossary");
      online = true;
      return health;
    } catch (error) {
      return null;
    }
  }

  const recorded = {
    "/transcribe": () => ({ words: VOXFIX_DEMO.words }),
    "/repair": (body) => {
      const script = (body.script || "").trim();
      if (script && script !== VOXFIX_DEMO.script) {
        throw new Error("This offline preview only knows the demo script. Start the companion to use yours.");
      }
      return script ? VOXFIX_DEMO.guided : VOXFIX_DEMO.unguided;
    },
    "/captions/srt": () => ({ path: "" }),
    "/captions/mov": (body) => ({ path: "", start: body.words[0].start }),
  };

  function send(method, path, body) {
    if (!online && !VoxHost.isPremiere) {
      const replay = recorded[path];
      if (!replay) return Promise.reject(new Error("Start the companion to edit the glossary."));
      return new Promise((resolve) => resolve(replay(body)));
    }
    return request(method, path, body);
  }

  return {
    connect,
    isOnline: () => online,
    get: (path) => send("GET", path),
    post: (path, body) => send("POST", path, body),
    put: (path, body) => send("PUT", path, body),
  };
})();
