import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

export const DEFAULT_WIDTH = 440;
export const MIN_WIDTH = 280;
/** Room the cue list keeps, however wide the side pane is dragged. */
const LIST_ROOM = 360;

const WIDTH_KEY = "cute.sidePaneWidth";
const COLLAPSED_KEY = "cute.sidePaneCollapsed";

/** The widest the pane can be in a window this wide. */
export function maxWidth(windowWidth: number): number {
  return Math.max(MIN_WIDTH, windowWidth - LIST_ROOM);
}

export function clampWidth(width: number, windowWidth: number): number {
  return Math.round(Math.min(Math.max(width, MIN_WIDTH), maxWidth(windowWidth)));
}

/** The side pane's width and whether it's collapsed, remembered across visits. */
export function useSidePane() {
  const [width, setWidthState] = useState(() => {
    const saved = Number(localStorage.getItem(WIDTH_KEY));
    return Number.isFinite(saved) && saved > 0 ? saved : DEFAULT_WIDTH;
  });
  const [collapsed, setCollapsedState] = useState(() => localStorage.getItem(COLLAPSED_KEY) === "yes");
  const [windowWidth, setWindowWidth] = useState(() => window.innerWidth);

  useEffect(() => {
    const onResize = () => setWindowWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const setWidth = (w: number) => {
    const clamped = clampWidth(w, window.innerWidth);
    setWidthState(clamped);
    localStorage.setItem(WIDTH_KEY, String(clamped));
  };
  const setCollapsed = (c: boolean) => {
    setCollapsedState(c);
    localStorage.setItem(COLLAPSED_KEY, c ? "yes" : "no");
  };
  return { width: clampWidth(width, windowWidth), setWidth, collapsed, setCollapsed };
}

interface Props {
  width: number;
  collapsed: boolean;
  onWidth: (width: number) => void;
  onCollapsed: (collapsed: boolean) => void;
  children: ReactNode;
}

/**
 * The right-hand pane: a fixed width whatever it shows, resized by dragging
 * its left edge (double-click resets it; arrow keys work when the edge has
 * focus), and collapsible to a thin strip.
 */
export function SidePane({ width, collapsed, onWidth, onCollapsed, children }: Props) {
  const drag = useRef<{ x: number; width: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  if (collapsed) {
    return (
      <button className="side-rail" onClick={() => onCollapsed(false)} title="Show the side panel" aria-label="Show the side panel">
        «
      </button>
    );
  }

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
    e.preventDefault();
    try {
      e.currentTarget.setPointerCapture(e.pointerId); // keep getting moves when the pointer leaves the edge
    } catch {
      // not a live pointer (e.g. a synthetic event); dragging still works while over the edge
    }
    drag.current = { x: e.clientX, width };
    setDragging(true);
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    onWidth(drag.current.width + (drag.current.x - e.clientX));
  };
  const endDrag = () => {
    drag.current = null;
    setDragging(false);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 64 : 16;
    if (e.key === "ArrowLeft") onWidth(width + step);
    else if (e.key === "ArrowRight") onWidth(width - step);
    else if (e.key === "Home") onWidth(DEFAULT_WIDTH);
    else return;
    e.preventDefault();
  };

  return (
    <>
      <div
        className={`splitter${dragging ? " dragging" : ""}`}
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize the side panel"
        aria-valuenow={width}
        aria-valuemin={MIN_WIDTH}
        tabIndex={0}
        title="Drag to resize; double-click to reset"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onDoubleClick={() => onWidth(DEFAULT_WIDTH)}
        onKeyDown={onKeyDown}
      >
        <button className="side-toggle" onClick={() => onCollapsed(true)} title="Hide the side panel" aria-label="Hide the side panel">
          »
        </button>
      </div>
      <aside className="inspector" style={{ width }}>
        {children}
      </aside>
    </>
  );
}
