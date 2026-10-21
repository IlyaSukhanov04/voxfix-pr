// Runs premiere.jsx against a small in-memory Premiere and prints the results as JSON.
const fs = require("fs");
const vm = require("vm");

const TICKS = 254016000000;
const list = (items, count) => Object.assign([...items], { [count]: items.length });
const time = (seconds) => ({ seconds });

function clip(path, start, end, inPoint, extra) {
  return {
    projectItem: path === null ? null : { getMediaPath: () => path },
    start: time(start),
    end: time(end),
    inPoint: time(inPoint),
    outPoint: time(inPoint + end - start),
    disabled: false,
    ...extra,
  };
}

function track(clips, { muted = false } = {}) {
  const self = {
    clips: list(clips, "numItems"),
    placed: [],
    isMuted: () => muted,
    isLocked: () => false,
    overwriteClip: (item, at) => self.placed.push([item.name, at]),
  };
  return self;
}

function build({ inPoint = "-400000", outPoint = "-400000", video, audio, markers = [] }) {
  const calls = { captions: [], playhead: null };
  const all = markers.map((name) => ({ name }));
  const sequence = {
    name: 'Reel "v1" \u2713',
    end: String(20 * TICKS),
    timebase: String(TICKS / 25),
    frameSizeHorizontal: 1080,
    frameSizeVertical: 1920,
    getInPoint: () => inPoint,
    getOutPoint: () => outPoint,
    audioTracks: list(audio || [], "numTracks"),
    videoTracks: list(video || [track([]), track([])], "numTracks"),
    markers: {
      getFirstMarker: () => all[0],
      getNextMarker: (m) => all[all.indexOf(m) + 1],
      deleteMarker: (m) => all.splice(all.indexOf(m), 1),
      createMarker: (at) => {
        const marker = { at, setColorByIndex: (c) => (marker.color = c) };
        all.push(marker);
        return marker;
      },
    },
    createCaptionTrack: (item, at, format) => calls.captions.push([item.name, at, format]),
    setPlayerPosition: (ticks) => (calls.playhead = ticks),
  };
  const bin = (name) => ({
    name,
    type: 2,
    children: list([], "numItems"),
    createBin(child) {
      const made = bin(child);
      this.children = list([...this.children, made], "numItems");
      return made;
    },
  });
  const project = {
    path: "/work/reel.prproj",
    activeSequence: sequence,
    rootItem: bin("root"),
    importFiles([path], quiet, target) {
      const item = {
        name: path.split("/").pop(),
        type: 1,
        getMediaPath: () => path.replace(/\//g, "\\").toUpperCase(),
      };
      target.children = list([...target.children, item], "numItems");
    },
  };
  function File(path) {
    this.exists = !/missing/.test(path);
    this.fsName = path;
    this.parent = { fsName: "/work" };
    this.open = () => true;
    this.read = () => "tok-en\r\n";
    this.close = () => {};
  }
  const context = {
    app: { project, enableQE() {} },
    qe: {
      project: {
        getActiveSequence: () => ({
          addTracks() {
            sequence.videoTracks = list([...sequence.videoTracks, track([])], "numTracks");
          },
        }),
      },
    },
    ProjectItemType: { BIN: 2, CLIP: 1 },
    Sequence: { CAPTION_FORMAT_SUBTITLE: 7 },
    File,
    Folder: function Folder() {},
    $: { os: "Windows", getenv: (name) => (name === "USERPROFILE" ? "C:/Users/me" : null) },
    JSON: undefined, // ExtendScript has none, so the script must not rely on it
  };
  vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), context);
  const run = (code) => JSON.parse(vm.runInContext(code, context));
  return { run, sequence, calls, markers: all, project };
}

const out = {};

{
  const audio = [
    track([clip("/music.wav", 0, 20, 0)], { muted: true }),
    track([
      clip("C:\\cam\\a.mp4", 1, 5, 10),
      clip("", 5, 6, 0),
      clip(null, 6, 7, 0),
      clip("C:\\cam\\b.mp4", 7, 9, 0, { disabled: true }),
    ]),
  ];
  out.sequence = build({ audio }).run("voxfix.getSequence()");
  out.marked = build({ audio, inPoint: "2.5", outPoint: "8" }).run("voxfix.getSequence()").range;
}
{
  const host = build({});
  out.captions = host.run('voxfix.addCaptionTrack("/out/a.srt")');
  out.captionCalls = host.calls.captions;
  out.bins = host.project.rootItem.children.map((b) => b.name);
  out.missing = host.run('voxfix.addCaptionTrack("/out/missing.srt")');
}
{
  const free = build({});
  out.overlay = free.run('voxfix.addOverlay("/out/o.mov", 1.5, 6.5)');
  out.overlayPlaced = free.sequence.videoTracks[1].placed;
  const busy = build({ video: [track([]), track([clip("/logo.png", 3, 4, 0)])] });
  out.overlayBusy = busy.run('voxfix.addOverlay("/out/o.mov", 1.5, 6.5)');
  out.untouched = busy.sequence.videoTracks[1].placed;
}
{
  const host = build({ markers: ["VoxFix: old > new", "VoxFix: b > c", "My chapter"] });
  const fixes = [
    { start: 1.25, original: "own", replacement: "alone", kind: "script", needs_review: true },
    { start: 2, original: "whisper ex", replacement: "WhisperX", kind: "glossary", needs_review: false },
  ];
  out.markers = host.run(`voxfix.addMarkers(${JSON.stringify(fixes)})`);
  out.markerList = host.markers.map(({ name, at, color }) => ({ name, at, color }));
  host.run("voxfix.seek(1.5)");
  out.playhead = host.calls.playhead;
  out.token = host.run("voxfix.readToken()");
}
{
  const host = build({});
  host.project.activeSequence = null;
  out.closed = host.run("voxfix.getSequence()");
}
console.log(JSON.stringify(out));
