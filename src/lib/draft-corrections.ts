// Drafts sometimes merge two separate resume facts: each EU customer's data is
// isolated, and there are 500 tenants overall. Never claim 500 EU customers.
export function correctDraft(text: string): string {
  return text
    .replace(/\b(?:over |about |all )?500\+? EU (?:customers|tenants|clients)(['\u2019]s?)?/gi,
      (_match, possessive) => possessive ? 'each EU customer\u2019s' : 'each EU customer')
    .replace(/\bmillions of users\b/gi, 'product teams across the company')
    .replace(/\bsav(ing|ed) millions\b/gi, 'sav$1 $250K a month');
}
