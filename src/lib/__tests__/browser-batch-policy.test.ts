/* eslint-disable @typescript-eslint/no-require-imports */
const policy = require('../../../extension/batch-policy.js');

describe('browser batch canary policy', () => {
  it('keeps the requested parallel capacity during a campaign', () => {
    expect(policy.capacity({ watch: false, canaryCompleted: 0 }, 7)).toBe(7);
    expect(policy.capacity({ watch: false, canaryCompleted: 4 }, 7)).toBe(7);
  });
  it('shows one application at a time unless watch mode is turned off', () => {
    expect(policy.capacity({}, 7)).toBe(1);
    expect(policy.capacity({ watch: true }, 7)).toBe(1);
  });
  it('isolates one application failure without stopping the cohort', () => {
    const failed = policy.outcome({ watch: false, canaryCompleted: 2 }, 'failed');
    expect(failed.canaryFailed).toBe(false);
    expect(failed.failedCount).toBe(1);
    expect(policy.capacity(failed, 7)).toBe(7);
  });
  it('counts completed and user-input terminal runs as conformance evidence', () => {
    expect(policy.outcome({ canaryCompleted: 0 }, 'waiting_for_user').canaryCompleted).toBe(1);
    expect(policy.outcome({ canaryCompleted: 1 }, 'submitted').canaryCompleted).toBe(2);
  });
  it('rolls over a full campaign only after active applications finish', () => {
    expect(policy.shouldRollover(50, 0, 50)).toBe(true);
    expect(policy.shouldRollover(50, 1, 50)).toBe(false);
    expect(policy.shouldRollover(49, 0, 50)).toBe(false);
  });
});
