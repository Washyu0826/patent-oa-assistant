// First-run expectation card flag (UX_IMPROVEMENT_SPECS item 5).
//
// localStorage key is versioned: bump to 'pm.intro.v2' after a major content
// change so every user sees the card once more. Reads and writes are both
// try/catch-wrapped (private mode / shared-workstation policies may block
// storage): a failed READ counts as "not seen" — guidance fails open, and the
// in-session dismiss still works through React state.

const KEY = 'pm.intro.v1';

export function hasSeenIntro() {
  try {
    return window.localStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

export function markIntroSeen() {
  try {
    window.localStorage.setItem(KEY, '1');
  } catch {
    // Storage unavailable: the card reappears next session. Acceptable.
  }
}
