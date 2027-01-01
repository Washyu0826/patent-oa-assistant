import { beforeEach, describe, expect, it, vi } from 'vitest';
import { hasSeenIntro, markIntroSeen } from './firstRun.js';

describe('firstRun flag', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('round-trips through localStorage', () => {
    expect(hasSeenIntro()).toBe(false);
    markIntroSeen();
    expect(hasSeenIntro()).toBe(true);
    expect(window.localStorage.getItem('pm.intro.v1')).toBe('1');
  });

  it('fails open (not seen) when reads throw, and swallows write failures', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(hasSeenIntro()).toBe(false);
    expect(() => markIntroSeen()).not.toThrow();
  });
});
