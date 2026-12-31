import { browserApplyUrl } from '@/lib/autoapply-support';
import { correctDraft } from '@/lib/draft-corrections';

export interface PhoneAnswer {
  name: string;
  label: string;
  /** text: copy and paste. choice: tap this option. blank: the user answers it. */
  kind: 'text' | 'choice' | 'blank';
  value: string;
  required: boolean;
  written: boolean;
}

export interface PhoneApplication {
  id: string;
  title: string;
  company: string;
  url: string;
  answers: PhoneAnswer[];
  blanks: number;
  longShot: boolean;
  openOnLaptop: boolean;
}

type Row = Record<string, unknown>;
interface Option { label?: unknown; value?: unknown }

const text = (value: unknown) => (value === null || value === undefined ? '' : String(value).trim());

// Jobs whose title asks for people who train models. Listed last, never hidden.
const LONG_SHOT = /\b(research(?:er)?|machine learning|computer vision|post-training|ml)\b/i;

export function toPhoneApplication(row: Row): PhoneApplication {
  const fields = (Array.isArray(row.prepared_data) ? row.prepared_data : []) as Row[];
  const answers: PhoneAnswer[] = [];
  for (const field of fields) {
    const label = text(field.label);
    const category = text(field.category);
    const isFile = text(field.type).includes('file') || field.source === 'file';
    // The resume has its own button, and a file box cannot be pasted into.
    if (!label || (isFile && !(category === 'cover_letter' && text(field.value)))) continue;
    const options = (Array.isArray(field.values) ? field.values : []) as Option[];
    const raw = text(field.value);
    const picked = options.find((option) => text(option.value) === raw)
      || options.find((option) => text(option.label).toLowerCase() === raw.toLowerCase());
    const empty = !raw || raw.toLowerCase() === 'unfilled' || (options.length > 0 && !picked);
    if (empty && field.required !== true) continue;
    answers.push({
      name: text(field.name) || label,
      label,
      kind: empty ? 'blank' : options.length ? 'choice' : 'text',
      value: empty ? '' : picked ? text(picked.label) : field.source === 'ai_drafted' ? correctDraft(raw) : raw,
      required: field.required === true,
      written: field.source === 'ai_drafted',
    });
  }
  return {
    id: text(row.id),
    title: text(row.job_title),
    company: text(row.company_name),
    url: browserApplyUrl(text(row.ats_type), text(row.job_url)),
    answers,
    blanks: answers.filter((answer) => answer.kind === 'blank').length,
    longShot: LONG_SHOT.test(text(row.job_title)),
    openOnLaptop: row.status === 'waiting_for_user',
  };
}

/** Quickest first; put-off ones and long shots at the end. */
export function phoneOrder(rows: Row[]): PhoneApplication[] {
  const later = new Set(rows.filter((row) => row.browser_stage === 'phone_later').map((row) => text(row.id)));
  const rank = (app: PhoneApplication) => (later.has(app.id) ? 200 : 0) + (app.longShot ? 100 : 0) + app.blanks;
  return rows.map(toPhoneApplication).sort((a, b) => rank(a) - rank(b) || a.company.localeCompare(b.company));
}
