'use client';

import { cn } from '@/lib/utils';
import { localDate, STATUS_LABELS, swCategoryLabel, type SocialWorkJob, type TrackedStatus } from '@/lib/social-work';

const TAG = 'rounded-md px-2 py-0.5 text-xs font-medium';
const NEUTRAL = 'bg-gray-100 text-gray-700 dark:bg-slate-700 dark:text-gray-200';

function requirementTags(badges: string[]) {
  const tags: { text: string; tone: string }[] = [];
  if (badges.includes('bachelors_ok')) tags.push({ text: "Bachelor's OK", tone: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-300' });
  if (badges.includes('no_degree_needed')) tags.push({ text: 'No degree needed', tone: NEUTRAL });
  if (badges.includes('check_degree')) tags.push({ text: 'Check degree', tone: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300' });
  if (badges.includes('license_needed')) tags.push({ text: 'State license', tone: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300' });
  const years = badges.find((b) => /^years_\d+$/.test(b))?.slice(6);
  if (years) tags.push({ text: years === '0' ? 'No experience needed' : `${years}+ yr experience`, tone: NEUTRAL });
  return tags;
}

function postedLabel(posted: string | null) {
  if (!posted) return null;
  const days = Math.round((Date.parse(localDate()) - Date.parse(posted.slice(0, 10))) / 86400000);
  return days <= 0 ? 'Posted today' : days === 1 ? 'Posted yesterday' : `Posted ${days} days ago`;
}

interface Props {
  job: SocialWorkJob;
  status?: TrackedStatus;
  asking: boolean;           // she opened the posting: ask whether she applied
  onOpen: () => void;
  onDismissAsk: () => void;
  onSetStatus: (s: TrackedStatus | null) => void;
}

export function SocialWorkCard({ job, status, asking, onOpen, onDismissAsk, onSetStatus }: Props) {
  const href = /^https?:\/\//.test(job.apply_url || job.url) ? (job.apply_url || job.url) : undefined;
  const categories = (job.role_types || []).map(swCategoryLabel).filter(Boolean) as string[];
  const applied = status && status !== 'saved';
  return (
    <article className="flex flex-col rounded-xl border border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-4">
      <p className="text-sm text-gray-500 dark:text-gray-400">{job.company_name}</p>
      <h3 className="mt-0.5 text-base font-semibold leading-snug text-gray-900 dark:text-white break-words">
        <a href={href} target="_blank" rel="noopener noreferrer" onClick={onOpen} className="hover:text-indigo-600 dark:hover:text-indigo-400">{job.title}</a>
      </h3>
      <p className="mt-1 text-sm text-gray-600 dark:text-gray-300">
        {job.work_modes?.includes('remote') && !/remote/i.test(job.location || '') ? `Remote · ${job.location}` : job.location}
      </p>
      {job.salary_text && <p className="mt-1 text-sm font-semibold text-gray-900 dark:text-white">{job.salary_text}</p>}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {requirementTags(job.badges || []).map((t) => <span key={t.text} className={cn(TAG, t.tone)}>{t.text}</span>)}
        {categories.map((c) => <span key={c} className={cn(TAG, NEUTRAL)}>{c}</span>)}
      </div>
      <p className="mt-3 text-xs text-gray-500 dark:text-gray-400">{job.is_active ? postedLabel(job.posted) : 'No longer listed'}</p>

      <div className="mt-auto pt-4">
        {asking && !applied ? (
          <div className="rounded-lg bg-indigo-50 dark:bg-indigo-950/50 p-3">
            <p className="text-sm font-medium text-gray-900 dark:text-white">Did you apply?</p>
            <div className="mt-2 flex gap-2">
              <button type="button" onClick={() => onSetStatus('applied')} className="min-h-[44px] flex-1 rounded-lg bg-indigo-600 px-3 text-sm font-semibold text-white hover:bg-indigo-700">Yes, I applied</button>
              <button type="button" onClick={onDismissAsk} className="min-h-[44px] rounded-lg border border-gray-300 dark:border-slate-600 px-3 text-sm font-medium text-gray-700 dark:text-gray-200">Not yet</button>
            </div>
          </div>
        ) : (
          <div className="flex gap-2">
            {applied ? (
              <label className="flex-1">
                <span className="sr-only">Status for {job.title}</span>
                <select value={status} onChange={(e) => onSetStatus(e.target.value as TrackedStatus)} className="min-h-[44px] w-full rounded-lg border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950/40 px-3 text-base font-semibold text-emerald-900 dark:text-emerald-200">
                  {(['applied', 'in_review', 'interviewing', 'offer', 'rejected'] as const).map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
                </select>
              </label>
            ) : (
              <a href={href} target="_blank" rel="noopener noreferrer" onClick={onOpen} className="flex min-h-[44px] flex-1 items-center justify-center rounded-lg bg-indigo-600 px-3 text-sm font-semibold text-white hover:bg-indigo-700">Apply</a>
            )}
            {applied ? (
              <button type="button" onClick={() => onSetStatus(null)} className="min-h-[44px] rounded-lg border border-gray-300 dark:border-slate-600 px-3 text-sm font-medium text-gray-700 dark:text-gray-200">Undo</button>
            ) : (
              <button type="button" aria-pressed={status === 'saved'} onClick={() => onSetStatus(status === 'saved' ? null : 'saved')} className={cn('min-h-[44px] rounded-lg border px-3 text-sm font-medium', status === 'saved' ? 'border-indigo-500 bg-indigo-50 text-indigo-700 dark:bg-indigo-950/50 dark:text-indigo-300' : 'border-gray-300 dark:border-slate-600 text-gray-700 dark:text-gray-200')}>
                {status === 'saved' ? 'Saved' : 'Save'}
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
