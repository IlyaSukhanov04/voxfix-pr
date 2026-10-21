/**
 * VoxFix host script. Runs inside Premiere Pro's ExtendScript engine (ES3).
 *
 * Every public function takes plain values and returns a JSON string:
 * {"ok": true, ...} or {"ok": false, "error": "..."}.
 */
var voxfix = (function () {
  var TICKS_PER_SECOND = 254016000000;
  var MARKER_PREFIX = "VoxFix: ";
  var GREEN = 0;
  var YELLOW = 4;

  // ExtendScript has no JSON object.
  function quote(text) {
    var out = '"';
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      var code = text.charCodeAt(i);
      if (ch === '"' || ch === "\\") {
        out += "\\" + ch;
      } else if (code < 32 || code > 126) {
        out += "\\u" + ("0000" + code.toString(16)).slice(-4);
      } else {
        out += ch;
      }
    }
    return out + '"';
  }

  function stringify(value) {
    var parts = [];
    var key;
    if (value === null || value === undefined) {
      return "null";
    }
    if (typeof value === "number") {
      return isFinite(value) ? String(value) : "null";
    }
    if (typeof value === "boolean") {
      return String(value);
    }
    if (typeof value === "string") {
      return quote(value);
    }
    if (value instanceof Array) {
      for (var i = 0; i < value.length; i++) {
        parts.push(stringify(value[i]));
      }
      return "[" + parts.join(",") + "]";
    }
    for (key in value) {
      if (value.hasOwnProperty(key)) {
        parts.push(quote(key) + ":" + stringify(value[key]));
      }
    }
    return "{" + parts.join(",") + "}";
  }

  /** Wrap a function so errors reach the panel instead of "EvalScript error." */
  function guarded(fn) {
    return function () {
      var result;
      try {
        result = fn.apply(null, arguments) || {};
        result.ok = true;
      } catch (error) {
        result = { ok: false, error: String(error.message || error) };
      }
      return stringify(result);
    };
  }

  function activeSequence() {
    var sequence = app.project ? app.project.activeSequence : null;
    if (!sequence) {
      throw new Error("Open a sequence first.");
    }
    return sequence;
  }

  /** In and out points in seconds. Premiere reports a large negative number when unset. */
  function markedRange(sequence, duration) {
    var start = Number(sequence.getInPoint());
    var end = Number(sequence.getOutPoint());
    var hasIn = isFinite(start) && start >= 0;
    var hasOut = isFinite(end) && end > 0;
    start = hasIn ? start : 0;
    end = hasOut ? end : duration;
    return end > start ? { start: start, end: end } : { start: 0, end: duration };
  }

  function clipsOn(track) {
    var clips = [];
    for (var i = 0; i < track.clips.numItems; i++) {
      var clip = track.clips[i];
      var item = clip.projectItem;
      // Nested sequences and generated graphics have no media file to transcribe.
      var path = item && item.getMediaPath ? item.getMediaPath() : "";
      var disabled = typeof clip.disabled === "boolean" && clip.disabled;
      if (path && !disabled && clip.outPoint.seconds > clip.inPoint.seconds) {
        clips.push({
          media_path: path,
          start: clip.start.seconds,
          end: clip.end.seconds,
          in_point: clip.inPoint.seconds,
          out_point: clip.outPoint.seconds
        });
      }
    }
    return clips;
  }

  /** Describe the active sequence. The first unmuted audio track with media is the voice. */
  function getSequence() {
    var sequence = activeSequence();
    var duration = Number(sequence.end) / TICKS_PER_SECOND;
    var clips = [];
    var trackName = "";
    for (var i = 0; i < sequence.audioTracks.numTracks && !clips.length; i++) {
      var track = sequence.audioTracks[i];
      if (!track.isMuted()) {
        clips = clipsOn(track);
        trackName = "A" + (i + 1);
      }
    }
    var projectFile = new File(app.project.path);
    return {
      name: sequence.name,
      duration: duration,
      range: markedRange(sequence, duration),
      width: Number(sequence.frameSizeHorizontal),
      height: Number(sequence.frameSizeVertical),
      fps: TICKS_PER_SECOND / Number(sequence.timebase),
      track: clips.length ? trackName : "",
      clips: clips,
      projectDir: app.project.path && projectFile.exists ? projectFile.parent.fsName : ""
    };
  }

  function samePath(a, b) {
    function clean(path) {
      return String(path).replace(/^\\\\\?\\/, "").replace(/\\/g, "/").toLowerCase();
    }
    return clean(a) === clean(b);
  }

  function findByPath(bin, path) {
    for (var i = 0; i < bin.children.numItems; i++) {
      var item = bin.children[i];
      if (item.type === ProjectItemType.BIN) {
        var nested = findByPath(item, path);
        if (nested) {
          return nested;
        }
      } else if (item.getMediaPath && samePath(item.getMediaPath(), path)) {
        return item;
      }
    }
    return null;
  }

  function captionBin() {
    var root = app.project.rootItem;
    for (var i = 0; i < root.children.numItems; i++) {
      var item = root.children[i];
      if (item.type === ProjectItemType.BIN && item.name === "VoxFix") {
        return item;
      }
    }
    return root.createBin("VoxFix");
  }

  function importFile(path) {
    if (!new File(path).exists) {
      throw new Error("File not found: " + path);
    }
    var bin = captionBin();
    app.project.importFiles([path], true, bin, false);
    var item = findByPath(bin, path) || findByPath(app.project.rootItem, path);
    if (!item) {
      throw new Error("Premiere did not import " + path);
    }
    return item;
  }

  /** Import an SRT and lay it on a new caption track. */
  function addCaptionTrack(path) {
    var sequence = activeSequence();
    if (!sequence.createCaptionTrack) {
      throw new Error("This Premiere version cannot create caption tracks from a script.");
    }
    var item = importFile(path);
    var format =
      typeof Sequence !== "undefined" ? Sequence.CAPTION_FORMAT_SUBTITLE : undefined;
    var made =
      format === undefined
        ? sequence.createCaptionTrack(item, 0)
        : sequence.createCaptionTrack(item, 0, format);
    if (made === false) {
      throw new Error("The SRT is in the VoxFix bin, but Premiere refused the caption track.");
    }
    return { item: item.name };
  }

  function isFree(track, start, end) {
    for (var i = 0; i < track.clips.numItems; i++) {
      var clip = track.clips[i];
      if (clip.start.seconds < end && clip.end.seconds > start) {
        return false;
      }
    }
    return !(track.isLocked && track.isLocked());
  }

  /** Index of the lowest track from V2 up that is empty in the range, adding one if needed. */
  function freeVideoTrack(sequence, start, end) {
    var tracks = sequence.videoTracks;
    for (var i = 1; i < tracks.numTracks; i++) {
      if (isFree(tracks[i], start, end)) {
        return i;
      }
    }
    var count = tracks.numTracks;
    app.enableQE();
    qe.project.getActiveSequence().addTracks(1, count, 0);
    if (sequence.videoTracks.numTracks <= count) {
      throw new Error("Add an empty video track above your footage and try again.");
    }
    return count;
  }

  /** Import the overlay and place it on V2, or the next free track, without overwriting. */
  function addOverlay(path, start, end) {
    var sequence = activeSequence();
    var item = importFile(path);
    var index = freeVideoTrack(sequence, start, end);
    sequence.videoTracks[index].overwriteClip(item, start);
    return { track: "V" + (index + 1) };
  }

  function clearMarkers(sequence) {
    var stale = [];
    var marker = sequence.markers.getFirstMarker();
    while (marker) {
      if (String(marker.name).indexOf(MARKER_PREFIX) === 0) {
        stale.push(marker);
      }
      marker = sequence.markers.getNextMarker(marker);
    }
    for (var i = 0; i < stale.length; i++) {
      sequence.markers.deleteMarker(stale[i]);
    }
    return stale.length;
  }

  /** Mark every fix: green for confident ones, yellow for ones worth a listen. */
  function addMarkers(fixes) {
    var sequence = activeSequence();
    var removed = clearMarkers(sequence);
    for (var i = 0; i < fixes.length; i++) {
      var fix = fixes[i];
      var marker = sequence.markers.createMarker(fix.start);
      marker.name = MARKER_PREFIX + fix.original + " > " + fix.replacement;
      marker.comments = "Repaired by " + fix.kind + (fix.needs_review ? ". Check this one." : ".");
      marker.setColorByIndex(fix.needs_review ? YELLOW : GREEN);
    }
    return { added: fixes.length, removed: removed };
  }

  function seek(seconds) {
    activeSequence().setPlayerPosition(String(Math.round(seconds * TICKS_PER_SECOND)));
  }

  function pickSrt() {
    var windows = $.os.indexOf("Windows") !== -1;
    var filter = windows
      ? "SubRip captions:*.srt"
      : function (file) {
          return file instanceof Folder || /\.srt$/i.test(file.name);
        };
    var file = File.openDialog("Choose an SRT file", filter, false);
    return { path: file ? file.fsName : "" };
  }

  /** The companion writes its access token to ~/.voxfix/token. */
  function readToken() {
    var home = $.getenv("USERPROFILE") || $.getenv("HOME");
    var file = new File(home + "/.voxfix/token");
    if (!file.exists) {
      return { token: "" };
    }
    file.encoding = "UTF-8";
    if (!file.open("r")) {
      throw new Error("Cannot read " + file.fsName);
    }
    var token = file.read();
    file.close();
    return { token: token.replace(/\s+/g, "") };
  }

  return {
    getSequence: guarded(getSequence),
    addCaptionTrack: guarded(addCaptionTrack),
    addOverlay: guarded(addOverlay),
    addMarkers: guarded(addMarkers),
    seek: guarded(seek),
    pickSrt: guarded(pickSrt),
    readToken: guarded(readToken)
  };
})();
