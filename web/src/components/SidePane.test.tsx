import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clampWidth, DEFAULT_WIDTH, MIN_WIDTH, SidePane, useSidePane } from "./SidePane";

beforeEach(() => localStorage.clear());
afterEach(cleanup);

describe("SidePane", () => {
  it("keeps the width between the minimum and what leaves room for the list", () => {
    expect(clampWidth(100, 1200)).toBe(MIN_WIDTH);
    expect(clampWidth(500, 1200)).toBe(500);
    expect(clampWidth(2000, 1200)).toBe(1200 - 360);
    expect(clampWidth(500, 500)).toBe(MIN_WIDTH); // a tiny window still gets the minimum
  });

  it("remembers the width and whether it's collapsed", () => {
    const first = renderHook(() => useSidePane());
    expect(first.result.current.width).toBe(DEFAULT_WIDTH);
    act(() => first.result.current.setWidth(520));
    act(() => first.result.current.setCollapsed(true));
    const second = renderHook(() => useSidePane());
    expect(second.result.current.width).toBe(520);
    expect(second.result.current.collapsed).toBe(true);
  });

  it("resizes by dragging the edge, by keyboard, and resets on double-click", () => {
    const onWidth = vi.fn();
    render(
      <SidePane width={400} collapsed={false} onWidth={onWidth} onCollapsed={() => {}}>
        <p>inside</p>
      </SidePane>,
    );
    expect((screen.getByText("inside").closest("aside") as HTMLElement).style.width).toBe("400px");
    const edge = screen.getByRole("separator", { name: "Resize the side panel" });
    edge.setPointerCapture = () => {};
    fireEvent.pointerDown(edge, { button: 0, clientX: 600, pointerId: 1 });
    fireEvent.pointerMove(edge, { clientX: 550, pointerId: 1 }); // dragged left: wider
    expect(onWidth).toHaveBeenLastCalledWith(450);
    fireEvent.pointerUp(edge, { pointerId: 1 });
    fireEvent.pointerMove(edge, { clientX: 500, pointerId: 1 }); // not dragging any more
    expect(onWidth).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(edge, { key: "ArrowRight" });
    expect(onWidth).toHaveBeenLastCalledWith(384);
    fireEvent.keyDown(edge, { key: "ArrowLeft", shiftKey: true });
    expect(onWidth).toHaveBeenLastCalledWith(464);
    fireEvent.doubleClick(edge);
    expect(onWidth).toHaveBeenLastCalledWith(DEFAULT_WIDTH);
  });

  it("collapses to a strip and comes back", () => {
    const onCollapsed = vi.fn();
    const { rerender } = render(
      <SidePane width={400} collapsed={false} onWidth={() => {}} onCollapsed={onCollapsed}>
        <p>inside</p>
      </SidePane>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Hide the side panel" }));
    expect(onCollapsed).toHaveBeenLastCalledWith(true);
    rerender(
      <SidePane width={400} collapsed onWidth={() => {}} onCollapsed={onCollapsed}>
        <p>inside</p>
      </SidePane>,
    );
    expect(screen.queryByText("inside")).toBeNull();
    expect(screen.queryByRole("separator")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show the side panel" }));
    expect(onCollapsed).toHaveBeenLastCalledWith(false);
  });
});
