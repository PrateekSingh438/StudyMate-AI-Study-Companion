"use client";
// Shared interaction hooks for overlay components.
import { useEffect } from "react";

// Close a dialog/drawer on Escape while it's open. Listens only while active,
// so stacked overlays and global shortcuts (see ChatPanel) are unaffected.
export function useEscapeKey(active: boolean, onClose: () => void) {
  useEffect(() => {
    if (!active) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, onClose]);
}
