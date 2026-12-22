// Fake File System Access handles for tests.
import type { DirHandle, FileHandle } from "../media";

export const file = (name: string, size = 3): FileHandle => ({
  kind: "file",
  name,
  getFile: async () => new File(["x".repeat(size)], name),
});

export const dir = (name: string, children: (FileHandle | DirHandle)[]): DirHandle => ({
  kind: "directory",
  name,
  async *entries() {
    for (const c of children) yield [c.name, c] as [string, FileHandle | DirHandle];
  },
});
