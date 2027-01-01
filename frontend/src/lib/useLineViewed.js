import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * Tracks which draft lines the reviewer has actually looked at (item 3):
 * a line counts as viewed after dwelling ≥`dwellMs` with ≥`threshold` of it
 * in the viewport, or on any explicit interaction (markViewed). Without
 * IntersectionObserver (old browsers, jsdom) it degrades to interaction-only.
 *
 * "Viewed" is a proxy for attention, not comprehension — the UI copy never
 * claims otherwise, nothing here is audited, and the export gate does not
 * depend on it.
 */
export function useLineViewed({ initial = [], dwellMs = 700, threshold = 0.6 } = {}) {
  const [viewed, setViewed] = useState(() => new Set(initial));
  const ioRef = useRef(undefined); // undefined = not built yet, null = unsupported
  const timersRef = useRef(new Map());
  const elsRef = useRef(new Map()); // id -> element

  const markViewed = useCallback((id) => {
    if (!id) return;
    setViewed((prev) => {
      if (prev.has(id)) return prev;
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  }, []);

  const ensureObserver = useCallback(() => {
    if (ioRef.current !== undefined) return ioRef.current;
    if (typeof IntersectionObserver === 'undefined') {
      ioRef.current = null;
      return null;
    }
    ioRef.current = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const id = entry.target.dataset?.lineViewId;
          if (!id) continue;
          const timers = timersRef.current;
          // NOT entry.isIntersecting: that is true at ANY overlap (including
          // the always-delivered initial entry for a 5%-visible line), which
          // would silently defeat the ≥threshold promise. The small epsilon
          // absorbs sub-pixel rounding at the crossing.
          if (entry.intersectionRatio >= threshold - 0.02) {
            if (!timers.has(id)) {
              timers.set(
                id,
                window.setTimeout(() => {
                  timers.delete(id);
                  markViewed(id);
                }, dwellMs)
              );
            }
          } else {
            const t = timers.get(id);
            if (t) {
              window.clearTimeout(t);
              timers.delete(id);
            }
          }
        }
      },
      // 0 too: scrolling from above-threshold straight out of the viewport
      // must deliver an entry that cancels the pending dwell timer.
      { threshold: [0, threshold] }
    );
    return ioRef.current;
  }, [dwellMs, threshold, markViewed]);

  /** Callback-ref style registration: register(el, id); el=null unregisters. */
  const register = useCallback(
    (el, id) => {
      if (!id) return;
      const io = ensureObserver();
      const prev = elsRef.current.get(id);
      if (prev && prev !== el) {
        io?.unobserve(prev);
        const t = timersRef.current.get(id);
        if (t) {
          window.clearTimeout(t);
          timersRef.current.delete(id);
        }
      }
      if (el) {
        el.dataset.lineViewId = id;
        elsRef.current.set(id, el);
        io?.observe(el);
      } else {
        elsRef.current.delete(id);
      }
    },
    [ensureObserver]
  );

  const resetViewed = useCallback((ids = []) => {
    setViewed(new Set(ids));
  }, []);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      ioRef.current?.disconnect?.();
      for (const t of timers.values()) window.clearTimeout(t);
      timers.clear();
    };
  }, []);

  return { viewed, markViewed, register, resetViewed };
}
