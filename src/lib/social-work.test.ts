import { localDate, progressOf } from './social-work';

describe('social work progress', () => {
  const now = new Date(2026, 11, 30, 21, 0); // Wednesday evening, local time
  it('counts applications but not saved jobs', () => {
    const p = progressOf([
      { status: 'saved', applied_at: null },
      { status: 'applied', applied_at: '2026-12-30' },
      { status: 'interviewing', applied_at: '2026-12-27' },
      { status: 'offer', applied_at: '2026-12-26' },
    ], now);
    expect(p).toEqual({ today: 1, week: 2, total: 3, interviews: 2, offers: 1 });
  });
  it('uses the local date', () => expect(localDate(now)).toBe('2026-12-30'));
});
