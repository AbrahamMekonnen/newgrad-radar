const EVENTS = [/afro ?tech/i, /nsbe|national society of black engineers/i,
  /recruiting event|career fair|hiring event|recruitment event/i, /^conference\b/i, /^in[- ]person event/i];

/** The "how did you hear" option for a recruiting event. A company's own event, or one that needs details, is left alone. */
export function eventOption(options: string[]): string | undefined {
  for (const event of EVENTS) {
    const match = options.find((o) => event.test(o.trim()) && !/below|specify/i.test(o));
    if (match) return match;
  }
  return undefined;
}
