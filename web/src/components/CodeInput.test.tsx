import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CodeInput, namedCues } from "./CodeInput";

afterEach(cleanup);

const OPTIONS = [
  { id: "3f2a-rain", label: "1 Rain" },
  { id: "9c1d-thunder", label: "2 Thunder" },
  { id: "list-1", label: "List: Main" },
];

const area = () => screen.getByRole("textbox", { name: "Script" }) as HTMLTextAreaElement;

describe("CodeInput", () => {
  it("stores what's typed, and nothing for an empty box", () => {
    const onChange = vi.fn();
    render(<CodeInput value={undefined} onChange={onChange} cueOptions={OPTIONS} />);
    fireEvent.change(area(), { target: { value: "show.go('x')" } });
    expect(onChange).toHaveBeenLastCalledWith("show.go('x')");
    fireEvent.change(area(), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith(undefined);
  });

  it("inserts a quoted cue id at the cursor", () => {
    const onChange = vi.fn();
    render(<CodeInput value="show.start()" onChange={onChange} cueOptions={OPTIONS} />);
    area().setSelectionRange(11, 11);
    fireEvent.change(screen.getByRole("combobox", { name: "Insert a cue id" }), { target: { value: "9c1d-thunder" } });
    expect(onChange).toHaveBeenLastCalledWith('show.start("9c1d-thunder")');
    expect(area().selectionStart).toBe(25);
  });

  it("indents with Tab, unless Esc came first", () => {
    const onChange = vi.fn();
    render(<CodeInput value="end" onChange={onChange} cueOptions={OPTIONS} />);
    area().setSelectionRange(0, 0);
    fireEvent.keyDown(area(), { key: "Tab" });
    expect(onChange).toHaveBeenLastCalledWith("  end");
    onChange.mockClear();
    fireEvent.keyDown(area(), { key: "Escape" });
    fireEvent.keyDown(area(), { key: "Tab" });
    fireEvent.keyDown(area(), { key: "Tab", shiftKey: true });
    expect(onChange).not.toHaveBeenCalled();
  });

  it("shows the cues a script names by their labels", () => {
    render(<CodeInput value={'show.start("3f2a-rain")\nshow.go(\'list-1\')'} onChange={() => {}} cueOptions={OPTIONS} />);
    const names = screen.getByLabelText("Cues this script names");
    expect(names.textContent).toContain("1 Rain");
    expect(names.textContent).toContain("List: Main");
    expect(names.textContent).not.toContain("Thunder");
  });

  it("finds only quoted ids", () => {
    expect(namedCues("-- 3f2a-rain", OPTIONS)).toEqual([]);
    expect(namedCues("show.stop('3f2a-rain')", OPTIONS).map((o) => o.id)).toEqual(["3f2a-rain"]);
  });
});
