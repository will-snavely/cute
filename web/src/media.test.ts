import { describe, expect, it } from "vitest";
import {
  cuePath,
  displayName,
  fileStatus,
  fromFileList,
  kindOf,
  kindsFor,
  normalizeDir,
  pathInFolder,
  scanDirectory,
} from "./media";
import { dir, file } from "./test/fakeFs";

describe("paths", () => {
  it("normalizes media_dir", () => {
    expect(normalizeDir(undefined)).toBe("media");
    expect(normalizeDir("./Sounds/")).toBe("Sounds");
    expect(normalizeDir("assets\\media")).toBe("assets/media");
    expect(normalizeDir(".")).toBe("");
  });

  it("builds cue paths under media_dir", () => {
    expect(cuePath(undefined, "sfx/rain.wav")).toBe("media/sfx/rain.wav");
    expect(cuePath("Sounds/", "rain.wav")).toBe("Sounds/rain.wav");
    expect(cuePath(".", "rain.wav")).toBe("rain.wav");
  });

  it("finds a cue's path inside the folder", () => {
    expect(pathInFolder(undefined, "media/sfx/rain.wav")).toBe("sfx/rain.wav");
    expect(pathInFolder("media", "./media/rain.wav")).toBe("rain.wav");
    expect(pathInFolder("media", "other/rain.wav")).toBeNull();
    expect(pathInFolder("media", "mediaX/rain.wav")).toBeNull();
    expect(pathInFolder(".", "rain.wav")).toBe("rain.wav");
    expect(pathInFolder(".", "../rain.wav")).toBeNull();
  });

  it("tells whether a cue's file is there", () => {
    const folder = { name: "media", files: [], truncated: false };
    const paths = new Set(["sfx/rain.wav"]);
    expect(fileStatus(folder, paths, undefined, "media/sfx/rain.wav")).toBe("found");
    expect(fileStatus(folder, paths, undefined, "media/sfx/thunder.wav")).toBe("missing");
    expect(fileStatus(folder, paths, undefined, "elsewhere/x.wav")).toBe("outside");
  });

  it("makes cue names from file names", () => {
    expect(displayName("sfx/Rain 2.wav")).toBe("Rain 2");
    expect(displayName(".hidden")).toBe(".hidden");
  });
});

describe("kinds", () => {
  it("knows media by extension", () => {
    expect(kindOf("a/B.WAV")).toBe("audio");
    expect(kindOf("clip.mov")).toBe("video");
    expect(kindOf("still.jpeg")).toBe("image");
    expect(kindOf("notes.txt")).toBeNull();
    expect(kindsFor("audio")).toEqual(["audio"]);
    expect(kindsFor("memo")).toBeNull();
  });
});

describe("reading folders", () => {
  it("scans a folder handle recursively, skipping hidden files", async () => {
    const folder = await scanDirectory(
      dir("Sounds", [file("b.wav", 10), file(".DS_Store"), dir("sfx", [file("rain.wav")]), file("a10.wav"), file("a2.wav")]),
    );
    expect(folder.name).toBe("Sounds");
    expect(folder.files.map((f) => f.path)).toEqual(["a2.wav", "a10.wav", "b.wav", "sfx/rain.wav"]);
    expect(folder.files.find((f) => f.path === "b.wav")!.size).toBe(10);
  });

  it("reads a folder <input>'s file list", () => {
    const f = (path: string) => {
      const x = new File(["abc"], path.split("/").pop()!);
      Object.defineProperty(x, "webkitRelativePath", { value: path });
      return x;
    };
    const folder = fromFileList([f("Sounds/rain.wav"), f("Sounds/.git/config"), f("Sounds/sfx/boom.wav")])!;
    expect(folder.name).toBe("Sounds");
    expect(folder.files.map((x) => x.path)).toEqual(["rain.wav", "sfx/boom.wav"]);
    expect(fromFileList([])).toBeNull();
  });
});
