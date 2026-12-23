import { useCallback, useRef, useState } from "react";
import { ContextMenu, type MenuItem } from "./ContextMenu";

export interface Menu {
  label: string;
  items: MenuItem[];
}

/**
 * Menus like a desktop app's (File, Edit, ...): click a title to open its
 * menu; while one is open, pointing at another title switches to it, and
 * Left/Right arrows move between them.
 */
export function MenuBar({ menus }: { menus: Menu[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const close = useCallback(() => setOpen(null), []);
  const current = open === null ? null : menus[open];
  const anchor = open === null ? null : buttons.current[open];
  const rect = anchor?.getBoundingClientRect();

  return (
    <nav className="menubar" role="menubar" aria-label="Main menu">
      {menus.map((menu, i) => (
        <button
          key={menu.label}
          ref={(el) => {
            buttons.current[i] = el;
          }}
          role="menuitem"
          aria-haspopup="menu"
          aria-expanded={open === i}
          className={open === i ? "open" : ""}
          onClick={() => setOpen(open === i ? null : i)}
          onMouseEnter={() => open !== null && open !== i && setOpen(i)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setOpen(i);
            }
          }}
        >
          {menu.label}
        </button>
      ))}
      {current && rect && (
        <ContextMenu
          key={open}
          x={rect.left}
          y={rect.bottom + 2}
          label={current.label}
          items={current.items}
          onClose={close}
          anchor={anchor}
          onSideways={(step) => setOpen(((open ?? 0) + step + menus.length) % menus.length)}
        />
      )}
    </nav>
  );
}
