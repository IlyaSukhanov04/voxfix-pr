/* Talks to Premiere through CEP, or to a stand-in timeline when opened in a browser. */
"use strict";

const VoxHost = (() => {
  const cep = window.__adobe_cep__;

  // JSON is a valid ES3 literal once these two line separators are escaped.
  const literal = (value) =>
    JSON.stringify(value === undefined ? null : value)
      .replace(/\u2028/g, "\\u2028")
      .replace(/\u2029/g, "\\u2029");

  function premiereCall(name, ...args) {
    return new Promise((resolve, reject) => {
      cep.evalScript(`voxfix.${name}(${args.map(literal).join(",")})`, (reply) => {
        let result;
        try {
          result = JSON.parse(reply);
        } catch (error) {
          reject(new Error("Premiere did not answer. Reopen the panel and try again."));
          return;
        }
        if (result.ok) resolve(result);
        else reject(new Error(result.error));
      });
    });
  }

  if (cep) return { isPremiere: true, call: premiereCall };

  const timeline = { captions: [], overlay: [], markers: [], onSeek: () => {}, onChange: () => {} };
  const preview = {
    getSequence: () => VOXFIX_DEMO.sequence,
    addCaptionTrack: () => {
      timeline.captions = timeline.cues();
      timeline.onChange();
      return {};
    },
    addOverlay: () => {
      timeline.overlay = timeline.cues();
      timeline.onChange();
      return { track: "V2" };
    },
    addMarkers: (fixes) => {
      timeline.markers = fixes;
      timeline.onChange();
      return { added: fixes.length, removed: 0 };
    },
    seek: (seconds) => {
      timeline.onSeek(seconds);
      return {};
    },
    pickSrt: () => {
      throw new Error("Importing an SRT needs Premiere. Try the demo transcript here.");
    },
    readToken: () => {
      const fromLink = new URLSearchParams(location.hash.slice(1)).get("token");
      if (fromLink) {
        sessionStorage.setItem("voxfix-token", fromLink);
        history.replaceState(null, "", location.pathname);
      }
      return { token: fromLink || sessionStorage.getItem("voxfix-token") || "" };
    },
  };

  return {
    isPremiere: false,
    timeline,
    call: async (name, ...args) => preview[name](...args),
  };
})();
