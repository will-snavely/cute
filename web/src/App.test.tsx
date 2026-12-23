import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { dir, file } from "./test/fakeFs";

const schema = {
  $defs: {
    CueList: { properties: { id: { type: "string" }, name: { type: "string" }, cues: { type: "array" } } },
    MemoCue: {
      description: "A note.",
      properties: {
        id: { type: "string", title: "Id" },
        type: { const: "memo" },
        number: { type: ["string", "number"], title: "Number" },
        name: { type: "string", title: "Name" },
      },
    },
    AudioCue: {
      properties: {
        id: { type: "string", title: "Id" },
        type: { const: "audio" },
        number: { type: ["string", "number"], title: "Number" },
        name: { type: "string", title: "Name" },
        file: { anyOf: [{ type: "string" }, { type: "null" }], title: "File" },
        color: { anyOf: [{ type: "string" }, { type: "null" }], title: "Color" },
      },
    },
    GroupCue: {
      properties: {
        id: { type: "string", title: "Id" },
        type: { const: "group" },
        number: { type: ["string", "number"], title: "Number" },
        name: { type: "string", title: "Name" },
        cues: { type: "array" },
      },
    },
    LightCue: {
      properties: {
        id: { type: "string", title: "Id" },
        type: { const: "light" },
        number: { type: ["string", "number"], title: "Number" },
        name: { type: "string", title: "Name" },
        levels: { type: "object", title: "Levels" },
      },
    },
    StopCue: {
      properties: {
        id: { type: "string", title: "Id" },
        type: { const: "stop" },
        name: { type: "string", title: "Name" },
        target: { type: "string", title: "Target" },
      },
      required: ["target"],
    },
  },
  properties: { title: { type: "string", title: "Title" }, cue_lists: { type: "array" } },
};

let checks: unknown[] = [];

beforeEach(() => {
  checks = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
      if (url === "/api/schema") return json(schema);
      if (url === "/api/config") return json({ google: null });
      if (url === "/api/format") return json({ text: JSON.stringify(body.show) });
      if (url === "/api/check") {
        checks.push(body.show);
        const stop = body.show.cue_lists[0].cues.find((c: { type: string }) => c.type === "stop");
        const errors = stop && !stop.target
          ? [{ message: "Field required", path: [], cue_id: stop.id, field: "target" }]
          : [];
        return json({ ok: errors.length === 0, show: null, errors, warnings: [] });
      }
      if (url === "/api/export/qlab") {
        // Every cue "has a problem", so the dialog has to name each one.
        const errors = body.show.cue_lists[0].cues.map((c: { id: string }) => ({
          message: "something's wrong",
          path: [],
          cue_id: c.id,
          field: "target",
          cue: "server name",
        }));
        return new Response(JSON.stringify({ ok: false, show: null, errors, warnings: [] }), { status: 422 });
      }
      if (url === "/api/export/qlc") {
        const first = body.show.cue_lists[0].cues[0];
        return json({
          filename: "Untitled (QLC+).zip",
          archive: btoa("PK fake zip"),
          files: ["Untitled.qxw", "cute-rgb.qxf"],
          setup_sheet: ["Patch an output for universe(s) 1"],
          warnings: [{ message: "QLC+ steps have no pre wait; it was left out", path: [], cue_id: first.id }],
        });
      }
      return new Response("not found", { status: 404 });
    }),
  );
});

/** Choose an item from the menu bar, e.g. File > Export…. */
function openMenu(menu: string, item: string) {
  fireEvent.click(screen.getByRole("menuitem", { name: menu }));
  fireEvent.click(screen.getByRole("menuitem", { name: item }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("drags a cue into a group and back out", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    fireEvent.click(screen.getByRole("button", { name: "group" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Preshow" } });
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Rain" } });

    const row = (name: string) => screen.getAllByRole("row").find((r) => r.textContent?.includes(name))!;
    const nameCell = (name: string) => row(name).querySelectorAll("td")[2] as HTMLElement;
    expect(nameCell("Rain").style.paddingLeft).toBe("0.5rem"); // top level

    // Drop on the group's row (its middle, in jsdom's zero-size layout): into the group.
    fireEvent.dragStart(row("Rain"));
    fireEvent.dragOver(row("Preshow"));
    expect(row("Preshow").className).toContain("drop-inside");
    fireEvent.drop(row("Preshow"));
    expect(nameCell("Rain").style.paddingLeft).toBe("1.75rem"); // inside the group
    expect(row("Preshow").textContent).toContain("1 cues");

    // A group can't be dropped into its own contents.
    fireEvent.dragStart(row("Preshow"));
    fireEvent.dragOver(row("Rain"));
    expect(row("Rain").className).not.toContain("drop-");
    fireEvent.dragEnd(row("Preshow"));

    // Drop below the list: back to the top level, at the end.
    fireEvent.dragStart(row("Rain"));
    fireEvent.dragOver(screen.getByTestId("drop-end"));
    fireEvent.drop(screen.getByTestId("drop-end"));
    expect(nameCell("Rain").style.paddingLeft).toBe("0.5rem");
    expect(row("Preshow").textContent).toContain("0 cues");
    await act(async () => {});
  });

  it("sets up a rig and sets light levels on it", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);

    // A light cue with no rig offers to set one up.
    fireEvent.click(screen.getByRole("button", { name: "light" }));
    fireEvent.click(await screen.findByRole("button", { name: "Set up the rig…" }));
    expect(screen.getByRole("heading", { name: "Rig" })).toBeTruthy();

    // Two fixtures: the second goes after the first in the patch, with the same type.
    fireEvent.click(screen.getByRole("button", { name: "+ Fixture" }));
    fireEvent.change(screen.getByLabelText("Type of f1"), { target: { value: "drgb" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Fixture" }));
    expect((screen.getByLabelText("Type of f2") as HTMLSelectElement).value).toBe("drgb");
    expect((screen.getByLabelText("Address of f2") as HTMLInputElement).value).toBe("1/5");
    const name = screen.getByLabelText("Name of f1");
    fireEvent.change(name, { target: { value: "Cyc L" } });
    fireEvent.blur(name);

    // A group with both.
    fireEvent.click(screen.getByRole("button", { name: "+ Group" }));
    const group = screen.getByRole("group", { name: "Group g1" });
    fireEvent.click(group.querySelectorAll("input[type=checkbox]")[0]);
    fireEvent.click(group.querySelectorAll("input[type=checkbox]")[1]);
    expect(screen.getByRole("button", { name: "Rig (2)" })).toBeTruthy();

    // Back to the cue: add the group at full, then turn it down and give it a color.
    fireEvent.click(screen.getAllByRole("row")[1]);
    fireEvent.change(screen.getByLabelText("Add a fixture or group"), { target: { value: "g1" } });
    fireEvent.change(screen.getByLabelText("Intensity value"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "set color" }));
    fireEvent.change(screen.getByLabelText("Color"), { target: { value: "#ff8800" } });
    // f1 by itself, which can be added once.
    fireEvent.change(screen.getByLabelText("Add a fixture or group"), { target: { value: "f1" } });
    expect(screen.getAllByRole("row")[1].textContent).toContain("g1 60 · f1 100");

    await waitFor(() => {
      const last = checks[checks.length - 1] as {
        rig: { fixtures: { id: string; name?: string; type?: string; address: string }[]; groups: { id: string; fixtures: string[] }[] };
        cue_lists: { cues: { levels?: unknown }[] }[];
      };
      expect(last.rig.fixtures).toEqual([
        { id: "f1", name: "Cyc L", type: "drgb", address: "1/1" },
        { id: "f2", type: "drgb", address: "1/5" },
      ]);
      expect(last.rig.groups).toEqual([{ id: "g1", fixtures: ["f1", "f2"] }]);
      expect(last.cue_lists[0].cues[0].levels).toEqual({ g1: { intensity: 60, color: "#ff8800" }, f1: 100 });
    });

    // Remove a row.
    fireEvent.click(screen.getByRole("button", { name: "Remove f1" }));
    expect(screen.getAllByRole("row")[1].textContent).not.toContain("f1");
    await act(async () => {});
  });

  it("groups, ungroups and deletes from a cue's right-click menu", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Rain" } });
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Wind" } });

    const row = (name: string) => screen.getAllByRole("row").find((r) => r.textContent?.includes(name));
    const nameCell = (name: string) => row(name)!.querySelectorAll("td")[2] as HTMLElement;
    const menuItem = (name: string) => screen.getByRole("menuitem", { name });

    // Group: Rain goes into a new group (numbered before it), which is selected.
    fireEvent.contextMenu(row("Rain")!);
    expect(screen.getByRole("menu")).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Ungroup" })).toBeNull(); // not a group
    expect((menuItem("Out of group") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(menuItem("Group"));
    expect(screen.queryByRole("menu")).toBeNull();
    expect(nameCell("Rain").style.paddingLeft).toBe("1.75rem");
    const groupRow = screen.getAllByRole("row").find((r) => r.textContent?.includes("1 cues"))!;
    expect(groupRow.getAttribute("aria-selected")).toBe("true");

    // Escape closes the menu without doing anything.
    fireEvent.contextMenu(row("Wind")!);
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();

    // Ungroup: Rain comes back out, the group goes away.
    fireEvent.contextMenu(groupRow);
    fireEvent.click(menuItem("Ungroup"));
    expect(nameCell("Rain").style.paddingLeft).toBe("0.5rem");
    expect(screen.queryByText("1 cues")).toBeNull();

    // Delete.
    fireEvent.contextMenu(row("Wind")!);
    fireEvent.click(menuItem("Delete"));
    expect(row("Wind")).toBeUndefined();
    expect(row("Rain")).toBeTruthy();
    await act(async () => {});
  });

  it("picks a cue color from swatches", async () => {
    render(<App />);
    await screen.findByText(/No cues yet/);
    fireEvent.click(screen.getByRole("button", { name: "audio" }));
    const hotPink = await screen.findByRole("radio", { name: "hot pink" });
    fireEvent.click(hotPink);
    expect(hotPink.getAttribute("aria-checked")).toBe("true");
    const stripe = document.querySelector("tbody .col-status") as HTMLElement;
    expect(stripe.style.boxShadow).toMatch(/inset/);
    expect(stripe.style.boxShadow).toMatch(/rgb\(255, 79, 163\)/); // hot pink's swatch
    expect(stripe.title).toBe("Color: hot pink");

    fireEvent.input(screen.getByLabelText("Custom color"), { target: { value: "#123456" } });
    expect(screen.getByText(/custom colors don't carry over to QLab/)).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "No color" }));
    expect((document.querySelector("tbody .col-status") as HTMLElement).style.boxShadow).toBe("");
    await act(async () => {});
  });

  it("names the cues behind export problems, and goes to them", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Rain" } });
    fireEvent.click(screen.getByLabelText(/Number new cues/)); // the second cue gets no number
    fireEvent.click(screen.getByRole("button", { name: "memo" }));

    openMenu("File", "Export…");
    fireEvent.click(screen.getByRole("radio", { name: "QLab 5" }));
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    await screen.findByText(/Fix these 2 problems/);
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("1 · Rain · target: something's wrong");
    expect(dialog.textContent).toContain("memo cue, #2 in Main · target: something's wrong");

    fireEvent.click(screen.getByRole("button", { name: "1 · Rain · target" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getAllByRole("row").find((r) => r.getAttribute("aria-selected") === "true")?.textContent).toContain(
      "Rain",
    );
    await act(async () => {});
  });

  it("has File, Edit, Show and Help menus", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    const bar = screen.getByRole("menubar", { name: "Main menu" });
    expect([...bar.querySelectorAll(":scope > button")].map((b) => b.textContent)).toEqual(["File", "Edit", "Show", "Help"]);

    // File: the file actions, with the save shortcut shown.
    fireEvent.click(screen.getByRole("menuitem", { name: "File" }));
    const file = screen.getByRole("menu", { name: "File" });
    expect([...file.querySelectorAll(".menu-label")].map((s) => s.textContent)).toEqual([
      "New", "Open file…", "Save", "Download YAML", "Download JSON", "Export…",
    ]);
    expect(file.textContent).toContain("Ctrl+S");

    // While one menu is open, pointing at another title switches to it.
    fireEvent.mouseEnter(screen.getByRole("menuitem", { name: "Edit" }));
    expect(screen.queryByRole("menu", { name: "File" })).toBeNull();
    expect((screen.getByRole("menuitem", { name: "Select a cue to edit it" }) as HTMLButtonElement).disabled).toBe(true);
    // Clicking the open title closes it.
    fireEvent.click(screen.getByRole("menuitem", { name: "Edit" }));
    expect(screen.queryByRole("menu")).toBeNull();

    // Edit acts on the selected cue.
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    openMenu("Edit", "Delete");
    expect(await screen.findByText(/No cues yet/)).toBeTruthy();

    // Show: opens the rig and the show settings.
    openMenu("Show", "Rig…");
    expect(screen.getByRole("heading", { name: /Rig/ })).toBeTruthy();
    expect((screen.getByRole("menuitem", { name: "Show" }) as HTMLElement).getAttribute("aria-expanded")).toBe("false");

    // Help: the privacy policy and terms open in a new tab.
    const open = vi.fn();
    vi.stubGlobal("open", open);
    openMenu("Help", "Privacy policy");
    expect(open).toHaveBeenLastCalledWith("privacy.html", "_blank", "noopener");
    openMenu("Help", "Terms of service");
    expect(open).toHaveBeenLastCalledWith("terms.html", "_blank", "noopener");
    await act(async () => {});
  });

  it("keeps the side pane one width, and brings it back from collapsed for the rig", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    const pane = () => document.querySelector("aside.inspector") as HTMLElement | null;
    const width = pane()!.style.width;
    openMenu("Show", "Rig…");
    expect(pane()!.style.width).toBe(width);
    openMenu("Show", "Show settings");
    expect(pane()!.style.width).toBe(width);

    fireEvent.click(screen.getByRole("button", { name: "Hide the side panel" }));
    expect(pane()).toBeNull();
    // Selecting a cue leaves it collapsed; asking for the rig opens it.
    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    expect(pane()).toBeNull();
    openMenu("Show", "Rig…");
    expect(pane()).not.toBeNull();
    await act(async () => {});
  });

  it("exports for QLC+ as a zip, and remembers the choice", async () => {
    localStorage.clear();
    const created: Blob[] = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => (created.push(b), "blob:x"), revokeObjectURL: () => {} });
    render(<App />);
    await screen.findByText(/No cues yet/);
    fireEvent.click(screen.getByRole("button", { name: "memo" }));

    openMenu("File", "Export…");
    fireEvent.click(screen.getByRole("radio", { name: "QLC+ 4" }));
    expect(screen.getByRole("dialog").textContent).toContain("Unzip it into the show folder");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    const save = await screen.findByRole("button", { name: "Download Untitled (QLC+).zip" });
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("cute-rgb.qxf");
    expect(dialog.textContent).toContain("Set up in QLC+ by hand");
    expect(dialog.textContent).toContain("no pre wait");
    fireEvent.click(save);
    expect(created[0].type).toBe("application/zip");
    expect(created[0].size).toBe("PK fake zip".length);

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    openMenu("File", "Export…");
    expect((screen.getByRole("radio", { name: "QLC+ 4" }) as HTMLInputElement).checked).toBe(true);
    await act(async () => {});
  });

  it("names downloads after the show's current title", async () => {
    localStorage.clear();
    vi.stubGlobal("URL", { ...URL, createObjectURL: () => "blob:x", revokeObjectURL: () => {} });
    const names: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    render(<App />);
    await screen.findByText(/No cues yet/);
    const title = screen.getByRole("textbox", { name: "Show title" });

    fireEvent.change(title, { target: { value: "Hamlet" } });
    openMenu("File", "Download YAML");
    await waitFor(() => expect(names).toEqual(["Hamlet.yaml"]));

    // Renamed after the first download: the next one follows the new title.
    fireEvent.change(title, { target: { value: "Hamlet, Act 2" } });
    openMenu("File", "Download YAML");
    await waitFor(() => expect(names).toEqual(["Hamlet.yaml", "Hamlet Act 2.yaml"]));
    expect(screen.getByText("Hamlet Act 2.yaml")).toBeTruthy();
    click.mockRestore();
  });

  it("picks a cue's file from a linked media folder", async () => {
    const handle = dir("Sounds", [file("Rain.wav"), file("notes.txt")]);
    window.showDirectoryPicker = vi.fn(async () => handle);
    render(<App />);
    await screen.findByText(/No cues yet/);

    fireEvent.click(screen.getByRole("button", { name: "audio" }));
    fireEvent.click(await screen.findByRole("button", { name: "Browse…" }));

    // Linking the folder sets the show's media folder, then lists audio files only.
    const pick = await screen.findByRole("button", { name: /Rain\.wav/ });
    expect(screen.queryByRole("button", { name: /notes\.txt/ })).toBeNull();
    fireEvent.click(pick);

    expect((screen.getByLabelText(/^File/) as HTMLInputElement).value).toBe("Sounds/Rain.wav");
    expect((screen.getByLabelText(/^Name/) as HTMLInputElement).value).toBe("Rain");
    expect(screen.getByText(/In your media folder/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Media: Sounds (2)" })).toBeTruthy();

    // A path that isn't in the folder is flagged.
    fireEvent.change(screen.getByLabelText(/^File/), { target: { value: "Sounds/Thunder.wav" } });
    expect(screen.getByText(/Not found in your media folder/)).toBeTruthy();
    expect(document.querySelector(".dot.missing")).toBeTruthy();
    delete window.showDirectoryPicker;
    await act(async () => {});
  });

  it("numbers new cues from their neighbors", async () => {
    localStorage.clear();
    render(<App />);
    await screen.findByText(/No cues yet/);
    const add = () => fireEvent.click(screen.getByRole("button", { name: "memo" }));
    const numbers = () => [...document.querySelectorAll("tbody .col-number")].map((td) => td.textContent);

    add();
    add();
    expect(numbers()).toEqual(["1", "2"]);

    fireEvent.click(screen.getAllByRole("row")[1]); // select cue 1
    add();
    expect(numbers()).toEqual(["1", "1.1", "2"]);

    fireEvent.click(screen.getByLabelText(/Number new cues/));
    add(); // after 1.1, with numbering off
    expect(numbers()).toEqual(["1", "1.1", "", "2"]);
    await act(async () => {});
  });

  it("adds and edits cues, and shows problems from the server", async () => {
    render(<App />);
    await screen.findByText(/No cues yet/);

    fireEvent.click(screen.getByRole("button", { name: "memo" }));
    const name = await screen.findByLabelText("Name");
    fireEvent.change(name, { target: { value: "House open" } });
    expect(screen.getAllByText("House open").length).toBeGreaterThan(0);

    // A stop cue added with the memo selected targets it.
    fireEvent.click(screen.getByRole("button", { name: "stop" }));
    const target = screen.getByLabelText(/Target/) as HTMLSelectElement;
    expect(target.selectedOptions[0].text).toContain("House open");

    // Without a target there's a problem; pointing it back at the memo clears it.
    const value = target.value;
    fireEvent.change(target, { target: { value: "" } });
    await waitFor(() => expect(screen.getByText("1 problem, 0 warnings")).toBeTruthy(), { timeout: 2000 });
    expect(screen.getAllByText("Field required").length).toBeGreaterThan(0);
    fireEvent.change(target, { target: { value } });
    await waitFor(() => expect(screen.getByText(/No problems/)).toBeTruthy(), { timeout: 2000 });

    const last = checks[checks.length - 1] as { cue_lists: { cues: { type: string; target?: string; id: string }[] }[] };
    const [memo, stop] = last.cue_lists[0].cues;
    expect(stop.target).toBe(memo.id);
    await act(async () => {});
  });
});
