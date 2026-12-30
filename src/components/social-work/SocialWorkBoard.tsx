'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { createClient } from '@/lib/supabase/client';
import { cn } from '@/lib/utils';
import { localDate, progressOf, SOCIAL_WORK_HREF, SW_CATEGORIES, US_STATES, type SocialWorkJob, type TrackedStatus } from '@/lib/social-work';
import { SocialWorkCard } from './SocialWorkCard';
import { SharedWithMe, ShareMyProgress } from './ProgressSharing';

const PAGE = 24;
const COLUMNS = 'id, title, company_name, location, url, apply_url, source, posted, role_types, badges, work_modes, salary_text, is_active, created_at';
const FILTERS_KEY = 'hr_sw_filters';

interface Tracked { status: TrackedStatus; applied_at: string | null; job: SocialWorkJob }
interface Filters { place: string; category: string; sort: 'date' | 'salary'; bachelors: boolean; noLicense: boolean }
const DEFAULTS: Filters = { place: '', category: '', sort: 'date', bachelors: false, noLicense: false };

type View = 'open' | 'saved' | 'applied';
const control = 'min-h-[44px] rounded-lg border border-gray-300 dark:border-slate-600 bg-white dark:bg-slate-800 px-3 text-base text-gray-900 dark:text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500';

export function SocialWorkBoard() {
  const [supabase] = useState(createClient);
  const router = useRouter();
  const [userId, setUserId] = useState<string | null | undefined>(undefined);
  const [jobs, setJobs] = useState<SocialWorkJob[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [tracked, setTracked] = useState<Map<string, Tracked>>(new Map());
  const [askingId, setAskingId] = useState<string | null>(null);
  const [view, setView] = useState<View>('open');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Filters>(DEFAULTS);
  const [ready, setReady] = useState(false);
  const request = useRef(0);

  useEffect(() => {
    try { setFilters({ ...DEFAULTS, ...JSON.parse(localStorage.getItem(FILTERS_KEY) || '{}') }); } catch { /* defaults */ }
    setReady(true);
  }, []);
  const change = (patch: Partial<Filters>) => setFilters((prev) => {
    const next = { ...prev, ...patch };
    try { localStorage.setItem(FILTERS_KEY, JSON.stringify(next)); } catch { /* not remembered */ }
    return next;
  });
  useEffect(() => {
    const t = setTimeout(() => setQuery(search.replace(/[,()%*\\"]/g, ' ').trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const loadTracked = useCallback(async (uid: string) => {
    const { data } = await supabase.from('saved_jobs')
      .select(`status, applied_at, job:jobs!inner(${COLUMNS}, job_field)`)
      .eq('user_id', uid).eq('job.job_field', 'social_work').order('updated_at', { ascending: false });
    setTracked(new Map(((data || []) as unknown as Tracked[]).map((t) => [t.job.id, t])));
  }, [supabase]);

  useEffect(() => {
    supabase.auth.getUser().then(({ data: { user } }) => setUserId(user?.id ?? null));
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_e, s) => setUserId(s?.user?.id ?? null));
    return () => subscription.unsubscribe();
  }, [supabase]);
  useEffect(() => { if (userId) loadTracked(userId); else setTracked(new Map()); }, [userId, loadTracked]);

  const load = useCallback(async (from: number) => {
    const mine = ++request.current;
    setLoading(true);
    let q = supabase.from('jobs').select(COLUMNS, { count: 'exact' }).eq('job_field', 'social_work').eq('is_active', true);
    if (query) q = q.or(`title.ilike.%${query}%,company_name.ilike.%${query}%,location.ilike.%${query}%`);
    if (filters.place === 'remote') q = q.contains('work_modes', ['remote']);
    else if (filters.place) q = q.ilike('location', `%, ${filters.place}%`);
    if (filters.category) q = q.contains('role_types', [filters.category]);
    if (filters.bachelors) q = q.contains('badges', ['bachelors_ok']);
    if (filters.noLicense) q = q.not('badges', 'cs', '{license_needed}');
    q = filters.sort === 'salary' ? q.order('salary_max', { ascending: false, nullsFirst: false }) : q.order('posted', { ascending: false, nullsFirst: false });
    const { data, count, error: failed } = await q.order('id').range(from, from + PAGE - 1);
    if (mine !== request.current) return; // a newer search replaced this one
    setLoading(false);
    if (failed) { setError('Jobs could not load. Check your connection and try again.'); return; }
    setError('');
    setTotal(count);
    setJobs((prev) => (from ? [...prev, ...((data || []) as unknown as SocialWorkJob[])] : ((data || []) as unknown as SocialWorkJob[])));
  }, [supabase, query, filters]);
  useEffect(() => { if (ready) load(0); }, [ready, load]);

  const setStatus = async (job: SocialWorkJob, status: TrackedStatus | null) => {
    if (!userId) { router.push(`/auth/signup?redirect=${encodeURIComponent(SOCIAL_WORK_HREF)}`); return; }
    const before = tracked.get(job.id);
    const appliedAt = !status || status === 'saved' ? null : before?.applied_at || localDate();
    setAskingId(null);
    setTracked((prev) => {
      const next = new Map(prev);
      if (status) next.set(job.id, { status, applied_at: appliedAt, job }); else next.delete(job.id);
      return next;
    });
    const { error: failed } = status
      ? await supabase.from('saved_jobs').upsert({ user_id: userId, job_id: job.id, status, applied_at: appliedAt, updated_at: new Date().toISOString() }, { onConflict: 'user_id,job_id' })
      : await supabase.from('saved_jobs').delete().eq('user_id', userId).eq('job_id', job.id);
    if (failed) { setError('That change was not saved. Try again.'); loadTracked(userId); } else setError('');
  };

  const all = useMemo(() => [...tracked.values()], [tracked]);
  const progress = progressOf(all);
  const savedRows = all.filter((t) => t.status === 'saved');
  const appliedRows = all.filter((t) => t.status !== 'saved');
  const shown = view === 'open' ? jobs : (view === 'saved' ? savedRows : appliedRows).map((t) => t.job);
  const signUp = `/auth/signup?redirect=${encodeURIComponent(SOCIAL_WORK_HREF)}`;
  const tabs: [View, string][] = [['open', `Open jobs${total === null ? '' : ` (${total.toLocaleString()})`}`], ['saved', `Saved (${savedRows.length})`], ['applied', `Applied (${appliedRows.length})`]];

  return (
    <div>
      <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Social work jobs</h1>
      <p className="mt-1 max-w-prose text-gray-600 dark:text-gray-300">Openings across the US and remote for someone with a bachelor&apos;s in social work, updated every morning. &ldquo;Check degree&rdquo; means the listing didn&apos;t say, so read it before applying.</p>

      {userId === null && (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-indigo-50 dark:bg-indigo-950/50 p-4">
          <p className="min-w-0 flex-1 basis-56 text-gray-900 dark:text-white">Sign up to save jobs and keep count of your applications.</p>
          <Link href={signUp} className="flex min-h-[44px] items-center rounded-lg bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700">Sign up</Link>
          <Link href={signUp.replace('signup', 'login')} className="flex min-h-[44px] items-center px-2 text-sm font-semibold text-indigo-700 dark:text-indigo-300">Log in</Link>
        </div>
      )}
      {userId && (
        <dl className="mt-4 grid grid-cols-4 divide-x divide-gray-200 dark:divide-slate-700 rounded-xl border border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-800 py-3 text-center">
          {([['Today', progress.today], ['This week', progress.week], ['All time', progress.total], ['Interviews', progress.interviews]] as const).map(([label, n]) => (
            <div key={label} className="flex flex-col-reverse"><dt className="text-xs text-gray-600 dark:text-gray-300 sm:text-sm">{label}</dt><dd className="text-2xl font-bold tabular-nums text-gray-900 dark:text-white">{n}</dd></div>
          ))}
        </dl>
      )}

      <div className="mt-6">{userId && <SharedWithMe />}</div>

      <div className="flex gap-1 overflow-x-auto border-b border-gray-200 dark:border-slate-700" role="group" aria-label="Which jobs to show">
        {tabs.map(([v, label]) => (
          <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)} className={cn('min-h-[44px] shrink-0 border-b-2 px-3 text-sm font-semibold', view === v ? 'border-indigo-600 text-indigo-700 dark:text-indigo-300' : 'border-transparent text-gray-600 dark:text-gray-300')}>{label}</button>
        ))}
      </div>

      {view === 'open' && (
        <div className="mt-4 grid grid-cols-2 gap-2 lg:grid-cols-[2fr_1fr_1.3fr_1fr]">
          <input id="sw-search" type="search" aria-label="Search" placeholder="Search job, employer or city" value={search} onChange={(e) => setSearch(e.target.value)} className={cn(control, 'col-span-2 w-full lg:col-span-1')} />
          <select id="sw-place" aria-label="Location" value={filters.place} onChange={(e) => change({ place: e.target.value })} className={cn(control, 'w-full')}>
            <option value="">Anywhere</option><option value="remote">Remote</option>
            {US_STATES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select id="sw-category" aria-label="Kind of work" value={filters.category} onChange={(e) => change({ category: e.target.value })} className={cn(control, 'w-full')}>
            <option value="">All kinds of work</option>
            {SW_CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
          <select id="sw-sort" aria-label="Sort by" value={filters.sort} onChange={(e) => change({ sort: e.target.value as Filters['sort'] })} className={cn(control, 'col-span-2 w-full lg:col-span-1')}>
            <option value="date">Newest first</option><option value="salary">Highest pay first</option>
          </select>
          <div className="col-span-2 flex flex-wrap gap-x-6 lg:col-span-4">
            {([['bachelors', "Says bachelor's is OK"], ['noLicense', 'Hide jobs needing a state license']] as const).map(([key, label]) => (
              <label key={key} className="flex min-h-[44px] items-center gap-2 text-sm text-gray-800 dark:text-gray-100">
                <input id={`sw-${key}`} type="checkbox" checked={filters[key]} onChange={(e) => change({ [key]: e.target.checked })} className="h-5 w-5 accent-indigo-600" />{label}
              </label>
            ))}
          </div>
        </div>
      )}

      {error && <div role="alert" className="mt-4 flex flex-wrap items-center gap-3 rounded-lg bg-red-50 dark:bg-red-950/40 p-3 text-sm text-red-800 dark:text-red-200">{error}<button type="button" onClick={() => load(0)} className="min-h-[44px] font-semibold underline">Try again</button></div>}

      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((job) => (
          <SocialWorkCard key={job.id} job={job} status={tracked.get(job.id)?.status} asking={askingId === job.id}
            onOpen={() => userId && setAskingId(job.id)} onDismissAsk={() => setAskingId(null)} onSetStatus={(s) => setStatus(job, s)} />
        ))}
      </div>
      {!shown.length && !(view === 'open' && loading) && !error && (
        <p className="py-10 text-center text-gray-600 dark:text-gray-300">
          {view === 'saved' ? 'Jobs you save show up here.' : view === 'applied' ? 'Jobs you apply to show up here.' : 'No jobs match these filters. Try a different location or kind of work.'}
        </p>
      )}
      {view === 'open' && loading && <p className="py-6 text-center text-sm text-gray-600 dark:text-gray-300" role="status">Loading jobs…</p>}
      {view === 'open' && !loading && total !== null && jobs.length < total && (
        <div className="mt-6 text-center"><button type="button" onClick={() => load(jobs.length)} className="min-h-[44px] rounded-lg border border-gray-300 dark:border-slate-600 px-6 text-sm font-semibold text-gray-900 dark:text-white">Show more jobs</button></div>
      )}
      {userId && <ShareMyProgress userId={userId} />}
      <p className="mt-8 text-xs text-gray-500 dark:text-gray-400">Some listings come from <a href="https://www.adzuna.com" target="_blank" rel="noopener noreferrer" className="underline">Jobs by Adzuna</a>.</p>
    </div>
  );
}
