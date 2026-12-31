import { eventOption } from '../event-source';

test('prefers a named event, then a general one, and skips company events', () => {
  expect(eventOption(['LinkedIn', 'Recruiting Event', 'AfroTech'])).toBe('AfroTech');
  expect(eventOption(['LinkedIn', 'Conference or Meetup'])).toBe('Conference or Meetup');
  expect(eventOption(['LinkedIn', 'EliseAI event or conference', 'Event (indicate below)'])).toBeUndefined();
});
