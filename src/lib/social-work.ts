import type { Job } from '@/lib/types';

/** Rows of the jobs table with job_field = 'social_work'. */
export type SocialWorkJob = Pick<
  Job, 'id' | 'title' | 'company_name' | 'location' | 'url' | 'apply_url' | 'source' | 'posted' | 'role_types' | 'is_active' | 'created_at'
> & { badges: string[] | null; work_modes: string[] | null; salary_text: string | null };

export const FIELD_PREF_KEY = 'hr_field';
export const SOCIAL_WORK_HREF = '/?field=social_work';

export const SW_CATEGORIES: { value: string; label: string }[] = [
  { value: 'sw_healthcare', label: 'Healthcare' },
  { value: 'sw_children', label: 'Children & families' },
  { value: 'sw_housing', label: 'Housing & resettlement' },
  { value: 'sw_crisis', label: 'Crisis & advocacy' },
  { value: 'sw_behavioral', label: 'Behavioral health' },
  { value: 'sw_aging', label: 'Aging & disability' },
  { value: 'sw_community', label: 'Community & other' },
];
export const swCategoryLabel = (v: string) => SW_CATEGORIES.find((c) => c.value === v)?.label;

export const US_STATES = 'AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(' ');

export type TrackedStatus = 'saved' | 'applied' | 'in_review' | 'interviewing' | 'offer' | 'rejected';
export const STATUS_LABELS: Record<TrackedStatus, string> = {
  saved: 'Saved', applied: 'Applied', in_review: 'In review', interviewing: 'Interview', offer: 'Offer', rejected: 'Not selected',
};

/** Today's date where the user is (applied_at is a DATE, so UTC would roll over in the evening). */
export function localDate(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export interface Progress { today: number; week: number; total: number; interviews: number; offers: number }

/** Counts applications. A saved job is not an application. Weeks start on Sunday, as on the tech board. */
export function progressOf(rows: { status: string; applied_at: string | null }[], now = new Date()): Progress {
  const sunday = new Date(now);
  sunday.setDate(now.getDate() - now.getDay());
  const today = localDate(now);
  const weekStart = localDate(sunday);
  const sent = rows.filter((r) => r.status !== 'saved');
  const day = (r: { applied_at: string | null }) => r.applied_at?.slice(0, 10) ?? '';
  return {
    today: sent.filter((r) => day(r) === today).length,
    week: sent.filter((r) => day(r) >= weekStart).length,
    total: sent.length,
    interviews: sent.filter((r) => r.status === 'interviewing' || r.status === 'offer').length,
    offers: sent.filter((r) => r.status === 'offer').length,
  };
}

/** The field named in recruiter email drafts, from the board this person uses. */
export function draftField(): string {
  try { if (localStorage.getItem(FIELD_PREF_KEY) === 'social_work') return 'social work'; } catch { /* default */ }
  return 'software engineering';
}
