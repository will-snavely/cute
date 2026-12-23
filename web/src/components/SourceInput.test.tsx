import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SourceInput } from "./SourceInput";

afterEach(cleanup);

describe("SourceInput", () => {
  it("sets a Drive file source from the picker", async () => {
    const onChange = vi.fn();
    const pick = vi.fn(async () => ({ id: "abc123", name: "thunder.wav" }));
    render(<SourceInput value={undefined} onChange={onChange} pickFromDrive={pick} />);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "From Drive…" })));
    expect(onChange).toHaveBeenCalledWith({ google_drive_file: "abc123", name: "thunder.wav" });
  });

  it("leaves the source alone when the picker is cancelled", async () => {
    const onChange = vi.fn();
    render(<SourceInput value="https://x/a.wav" onChange={onChange} pickFromDrive={async () => null} />);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "From Drive…" })));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("shows a Drive file by name, and can change or remove it", async () => {
    const onChange = vi.fn();
    const pick = vi.fn(async () => ({ id: "new", name: "rain.wav" }));
    render(<SourceInput value={{ google_drive_file: "abc123", name: "thunder.wav" }} onChange={onChange} pickFromDrive={pick} />);
    expect(screen.getByText("thunder.wav")).toBeTruthy();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Change…" })));
    expect(onChange).toHaveBeenLastCalledWith({ google_drive_file: "new", name: "rain.wav" });
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(onChange).toHaveBeenLastCalledWith(undefined);
  });

  it("edits a URL, and has no Drive button without Drive", () => {
    const onChange = vi.fn();
    render(<SourceInput value={undefined} onChange={onChange} />);
    expect(screen.queryByRole("button", { name: "From Drive…" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Source URL"), { target: { value: "https://example.com/a.wav " } });
    expect(onChange).toHaveBeenLastCalledWith("https://example.com/a.wav");
    expect((screen.getByLabelText("Source URL") as HTMLInputElement).value).toBe("https://example.com/a.wav ");
    fireEvent.change(screen.getByLabelText("Source URL"), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith(undefined);
  });

  it("edits other sources (a folder file) as YAML", () => {
    const onChange = vi.fn();
    render(<SourceInput value={{ folder: "sfx", name: "a.wav" }} onChange={onChange} />);
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    expect(box.value).toContain("folder: sfx");
    fireEvent.change(box, { target: { value: "{folder: sfx, name: b.wav}" } });
    fireEvent.blur(box);
    expect(onChange).toHaveBeenLastCalledWith({ folder: "sfx", name: "b.wav" });
  });
});
