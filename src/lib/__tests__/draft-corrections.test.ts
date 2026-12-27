import { correctDraft } from '../draft-corrections';

describe('draft corrections', () => {
  it('does not turn tenants into EU customers', () => {
    expect(correctDraft('a library that isolates 500 EU customers with CMEK')).toBe('a library that isolates each EU customer with CMEK');
    expect(correctDraft('across 500 tenants, isolating each EU customer')).toBe('across 500 tenants, isolating each EU customer');
  });
  it('keeps savings and scale to what the resume says', () => {
    expect(correctDraft('saving millions')).toBe('saving $250K a month');
  });
});
