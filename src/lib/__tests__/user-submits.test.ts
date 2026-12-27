import { readFileSync } from 'fs';
import { join } from 'path';

const content = readFileSync(join(__dirname, '../../../extension/content.js'), 'utf8');

describe('only the user submits', () => {
  it('stops for review before the only code that presses Submit', () => {
    const gate = content.indexOf('Check the answers, then press Submit yourself');
    expect(gate).toBeGreaterThan(0);
    expect(content.slice(gate, gate + 200)).toContain('return false');
    expect(content.indexOf('submit.click()')).toBeGreaterThan(gate);
    expect(content.indexOf('.requestSubmit(')).toBeGreaterThan(gate);
    expect(content.match(/submit\.click\(\)/g)).toHaveLength(1);
  });
});
