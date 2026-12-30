'use client';

import { useCallback, useEffect, useState } from 'react';
import { createClient } from '@/lib/supabase/client';
import { progressOf, STATUS_LABELS, type TrackedStatus } from '@/lib/social-work';

interface SharedRow {
  owner_id: string; owner_name: string; job_id: string | null; title: string | null; company_name: string | null;
  location: string | null; url: string | null; status: string | null; applied_at: string | null;
}
interface Share { owner_id: string; viewer_id: string; viewer_email: string }

const field = 'min-h-[44px] w-full rounded-lg border border-gray-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-3 text-base text-gray-900 dark:text-white';
const panel = 'rounded-xl border border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-4';

/** People who chose to share their progress with the signed-in user. */
export function SharedWithMe() {
  const [supabase] = useState(createClient);
  const [rows, setRows] = useState<SharedRow[]>([]);
  useEffect(() => {
    supabase.rpc('get_shared_progress').then(({ data }) => setRows((data as SharedRow[] | null) || []));
  }, [supabase]);

  const owners = [...new Map(rows.map((r) => [r.owner_id, r.owner_name])).entries()];
  return (
    <>
      {owners.map(([id, name]) => {
        const sent = rows.filter((r) => r.owner_id === id && r.job_id && r.status !== 'saved');
        const p = progressOf(sent.map((r) => ({ status: r.status || '', applied_at: r.applied_at })));
        return (
          <section key={id} className={`${panel} mb-6`} aria-label={`${name}'s progress`}>
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">{name}&apos;s applications</h2>
            <p className="mt-1 text-sm text-gray-600 dark:text-gray-300">
              {p.today} today, {p.week} this week, {p.total} in total. {p.interviews} led to an interview.
            </p>
            {sent.length > 0 && (
              <details className="mt-2">
                <summary className="flex min-h-[44px] cursor-pointer items-center text-sm font-semibold text-indigo-600 dark:text-indigo-400">See each job</summary>
                <ul className="divide-y divide-gray-100 dark:divide-slate-700">
                  {sent.map((r) => (
                    <li key={r.job_id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                      <span className="min-w-0 text-gray-900 dark:text-white">{r.title}<span className="block text-gray-500 dark:text-gray-400">{r.company_name}{r.location ? `, ${r.location}` : ''}</span></span>
                      <span className="shrink-0 text-gray-600 dark:text-gray-300">{STATUS_LABELS[r.status as TrackedStatus] || r.status}{r.applied_at ? ` ${r.applied_at.slice(5).replace('-', '/')}` : ''}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        );
      })}
    </>
  );
}

/** Lets the job seeker choose who can see their progress, and stop at any time. */
export function ShareMyProgress({ userId }: { userId: string }) {
  const [supabase] = useState(createClient);
  const [shares, setShares] = useState<Share[]>([]);
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const { data } = await supabase.from('progress_shares').select('owner_id, viewer_id, viewer_email').eq('owner_id', userId);
    setShares((data as Share[] | null) || []);
  }, [supabase, userId]);
  useEffect(() => { load(); }, [load]);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const { error } = await supabase.rpc('share_progress', { p_viewer_email: email, p_name: name });
    setBusy(false);
    setMessage(error ? `${error.message}. Check the email they use here.` : 'Shared. They will see it on their Social work tab.');
    if (!error) { setEmail(''); load(); }
  };
  const stop = async (viewerId: string) => {
    const { error } = await supabase.from('progress_shares').delete().eq('owner_id', userId).eq('viewer_id', viewerId);
    setMessage(error ? 'Could not stop sharing. Try again.' : 'Stopped sharing.');
    load();
  };

  return (
    <details className={`${panel} mt-8`}>
      <summary className="cursor-pointer font-semibold text-gray-900 dark:text-white">
        {shares.length ? `Sharing progress with ${shares.map((s) => s.viewer_email).join(', ')}` : 'Share my progress with someone'}
      </summary>
      <p className="mt-2 max-w-prose text-sm text-gray-600 dark:text-gray-300">
        They see which jobs you applied to, when, and the status. They never see your notes or jobs you only saved.
      </p>
      {shares.map((s) => (
        <div key={s.viewer_id} className="mt-3 flex items-center justify-between gap-3">
          <span className="min-w-0 break-words text-sm text-gray-900 dark:text-white">{s.viewer_email}</span>
          <button type="button" onClick={() => stop(s.viewer_id)} className="min-h-[44px] shrink-0 rounded-lg border border-gray-300 dark:border-slate-600 px-3 text-sm font-medium text-gray-700 dark:text-gray-200">Stop sharing</button>
        </div>
      ))}
      <form onSubmit={add} className="mt-3 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
        <label className="text-sm text-gray-700 dark:text-gray-200">Your first name<input id="share-name" required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} className={`${field} mt-1`} /></label>
        <label className="text-sm text-gray-700 dark:text-gray-200">Their account email<input id="share-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className={`${field} mt-1`} /></label>
        <button type="submit" disabled={busy} className="min-h-[44px] rounded-lg bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60">Share</button>
      </form>
      <p role="status" className="mt-2 text-sm text-gray-700 dark:text-gray-200">{message}</p>
    </details>
  );
}
