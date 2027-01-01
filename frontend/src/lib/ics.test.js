import { describe, expect, it } from 'vitest';
import { buildDeadlineIcs, buildLastDayIcs } from './ics.js';

const t = (key, opts) => (opts?.caseId ? `${key}:${opts.caseId}` : key);
const unfolded = (ics) => ics.replaceAll('\r\n ', '');

describe('buildDeadlineIcs', () => {
  const deadline = {
    statutory_deadline: '2025-07-15T00:00:00Z',
    recommended_internal_deadline: '2025-07-08T00:00:00Z',
    holiday_calendar_version: '2025.1+2026.1',
    warnings: ['a, b; c'],
  };

  it('emits two all-day events with exclusive DTEND and alarms', () => {
    const ics = buildDeadlineIcs({ caseId: 'CASE-1', deadline, t });
    expect(ics).toContain('DTSTART;VALUE=DATE:20250715');
    expect(ics).toContain('DTEND;VALUE=DATE:20250716');
    expect(ics).toContain('DTSTART;VALUE=DATE:20250708');
    expect(ics).toContain('TRIGGER:-P7D');
    expect(ics).toContain('TRIGGER:-P3D');
    expect(ics).toContain('UID:CASE-1-statutory@citewall.local');
  });

  it('uses CRLF line endings and escapes TEXT values (RFC 5545)', () => {
    const ics = buildDeadlineIcs({ caseId: 'CASE-1', deadline, t });
    expect(ics.split('\r\n')[0]).toBe('BEGIN:VCALENDAR');
    expect(unfolded(ics)).toContain('a\\, b\\; c');
  });

  it('rolls DTEND across a month boundary', () => {
    const ics = buildDeadlineIcs({
      caseId: 'C',
      deadline: { statutory_deadline: '2025-04-30' },
      t,
    });
    expect(ics).toContain('DTEND;VALUE=DATE:20250501');
    expect(ics).not.toContain('internal@');
  });

  it('returns null when there is no parsable statutory deadline', () => {
    expect(buildDeadlineIcs({ caseId: 'C', deadline: {}, t })).toBeNull();
    expect(buildDeadlineIcs({ caseId: 'C', deadline: { statutory_deadline: 'x' }, t })).toBeNull();
  });
});

describe('buildLastDayIcs', () => {
  const event = {
    uid: '115999042-office_action@patentmind.local',
    date: '2027-02-11T23:59:00+08:00',
    title: '最後一天：回覆智慧局的審查意見通知函',
    description:
      '申請案號：115999042\n規則尚未經專利師覆核，送件前請再向智慧局或專利師確認。',
  };

  it('is one event on the last day, with reminders at nine two weeks and three days before', () => {
    const ics = buildLastDayIcs(event);
    expect(ics.match(/BEGIN:VEVENT/g)).toHaveLength(1);
    expect(ics).toContain('DTSTART;VALUE=DATE:20270211');
    expect(ics.match(/^TRIGGER:.*$/gm).map((l) => l.trim())).toEqual([
      'TRIGGER:-P13DT15H',
      'TRIGGER:-P2DT15H',
    ]);
    expect(unfolded(ics)).toContain(`SUMMARY:${event.title}`);
    expect(unfolded(ics)).toContain('申請案號：115999042\\n規則尚未經專利師覆核，送件前');
  });

  it('keeps every line within 75 octets without cutting a character in two', () => {
    const lines = buildLastDayIcs(event).split('\r\n');
    expect(Math.max(...lines.map((l) => new TextEncoder().encode(l).length))).toBeLessThanOrEqual(75);
    expect(lines.join('')).not.toContain('\uFFFD');
  });

  it('makes no file without a date', () => {
    expect(buildLastDayIcs({ ...event, date: null })).toBeNull();
  });
});
