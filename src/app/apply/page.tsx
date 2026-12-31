'use client';

import { useCallback, useEffect, useState } from 'react';
import { AuthGuard } from '@/components/auth/AuthGuard';
import type { PhoneAnswer, PhoneApplication } from '@/lib/phone-apply';

const KEY = 'phone-apply-current';
const remember = (id: string) => { try { localStorage.setItem(KEY, id); } catch { /* private mode */ } };
const remembered = () => { try { return localStorage.getItem(KEY); } catch { return null; } };

export default function PhoneApplyPage() {
  return <AuthGuard>{() => <PhoneApply />}</AuthGuard>;
}

function PhoneApply() {
  const [apps, setApps] = useState<PhoneApplication[] | null>(null);
  const [resume, setResume] = useState<{ url: string; name: string } | null>(null);
  const [sent, setSent] = useState(0);
  const [index, setIndex] = useState(0);
  const [opened, setOpened] = useState<Set<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setError('');
    try {
      const response = await fetch('/api/auto-apply/phone', { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = await response.json();
      const list = data.applications as PhoneApplication[];
      setApps(list);
      setSent(data.sentToday || 0);
      if (data.resumeUrl) setResume({ url: data.resumeUrl, name: data.resumeName });
      // Phones often reload a page after another tab was used: stay on the same job.
      const at = list.findIndex((item) => item.id === remembered());
      setIndex(at >= 0 ? at : 0);
    } catch {
      setError('Could not load your applications. Check your connection and try again.');
    }
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const app = apps?.[index];

  const show = (next: number) => {
    if (!apps?.length) return;
    const at = (next + apps.length) % apps.length;
    setIndex(at); setConfirming(false); setCopied(''); setError('');
    remember(apps[at].id);
    window.scrollTo({ top: 0 });
  };

  const copy = async (answer: PhoneAnswer) => {
    try {
      await navigator.clipboard.writeText(answer.value);
      setCopied(answer.name);
    } catch {
      setError('Copy did not work. Press and hold the answer to copy it.');
    }
  };

  const start = (item: PhoneApplication) => {
    remember(item.id);
    setOpened((before) => new Set(before).add(item.id));
    void fetch('/api/auto-apply/phone', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, keepalive: true,
      body: JSON.stringify({ id: item.id, action: 'start' }),
    }).catch(() => undefined);
  };

  const later = (item: PhoneApplication) => {
    void fetch('/api/auto-apply/phone', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: item.id, action: 'later' }),
    }).catch(() => undefined);
    show(index + 1);
  };

  const finish = async (item: PhoneApplication, status: 'applied' | 'skipped') => {
    setBusy(true); setError('');
    try {
      const response = await fetch('/api/auto-apply/inbox', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: item.id, status, confirmedSubmitted: status === 'applied' }),
      });
      if (!response.ok) throw new Error();
      const rest = (apps || []).filter((other) => other.id !== item.id);
      const at = Math.min(index, Math.max(rest.length - 1, 0));
      setApps(rest); setIndex(at); setConfirming(false); setCopied('');
      if (rest[at]) remember(rest[at].id);
      if (status === 'applied') setSent((count) => count + 1);
      window.scrollTo({ top: 0 });
    } catch {
      setError('That did not save. Try again.');
    }
    setBusy(false);
  };

  if (error && !apps) {
    return (
      <main className="max-w-lg mx-auto p-6 text-center">
        <p className="text-gray-700 dark:text-gray-200">{error}</p>
        <button onClick={() => void load()} className="mt-4 min-h-12 px-6 rounded-xl bg-blue-600 text-white font-semibold">Try again</button>
      </main>
    );
  }
  if (!apps) return <main className="max-w-lg mx-auto p-6 text-gray-500">Loading...</main>;
  if (!app) {
    return (
      <main className="max-w-lg mx-auto p-6 text-center">
        <h1 className="text-xl font-bold text-gray-900 dark:text-white">Nothing left to send</h1>
        <p className="mt-2 text-gray-600 dark:text-gray-300">New applications show up here once they are prepared.</p>
      </main>
    );
  }

  const written = app.answers.filter((answer) => answer.kind === 'text' && answer.written);
  const blanks = app.answers.filter((answer) => answer.kind === 'blank');
  const choices = app.answers.filter((answer) => answer.kind === 'choice');
  const basics = app.answers.filter((answer) => answer.kind === 'text' && !answer.written);
  const resumeLink = resume && `${resume.url}${resume.url.includes('?') ? '&' : '?'}download=${encodeURIComponent(resume.name)}`;

  return (
    <main className="max-w-lg mx-auto px-4 pt-4 pb-44">
      <div className="flex items-center justify-between text-sm text-gray-500 dark:text-gray-400">
        <span>{index + 1} of {apps.length}</span>
        <span>{sent} sent in the last day</span>
      </div>

      <h1 className="mt-3 text-2xl font-bold text-gray-900 dark:text-white">{app.company}</h1>
      <p className="text-gray-700 dark:text-gray-200">{app.title}</p>
      {app.longShot && (
        <p className="mt-2 text-sm text-amber-800 dark:text-amber-300">Long shot: this title usually asks for model training experience.</p>
      )}
      {app.openOnLaptop && (
        <p className="mt-2 text-sm text-amber-800 dark:text-amber-300">This one was also opened on your laptop. Send it from only one place.</p>
      )}

      <a href={app.url} target="_blank" rel="noopener noreferrer" onClick={() => start(app)}
        className="mt-4 flex min-h-12 items-center justify-center rounded-xl bg-blue-600 px-4 font-semibold text-white">
        {opened.has(app.id) ? 'Open the form again' : 'Open the form'}
      </a>
      {resumeLink && (
        <a href={resumeLink} className="mt-2 flex min-h-12 items-center justify-center rounded-xl border border-gray-300 dark:border-slate-600 px-4 font-medium text-gray-800 dark:text-gray-100">
          Save my resume to this phone
        </a>
      )}

      {blanks.length > 0 && (
        <Section title="You answer these">
          {blanks.map((answer) => (
            <p key={answer.name} className="py-3 text-gray-900 dark:text-gray-100 break-words">{answer.label}</p>
          ))}
        </Section>
      )}
      {written.length > 0 && (
        <Section title="Copy these answers">
          {written.map((answer) => <TextAnswer key={answer.name} answer={answer} copied={copied === answer.name} onCopy={copy} />)}
        </Section>
      )}
      {choices.length > 0 && (
        <Section title="Choose these">
          {choices.map((answer) => (
            <div key={answer.name} className="py-3">
              <p className="text-sm text-gray-600 dark:text-gray-300 break-words">{answer.label}</p>
              <p className="font-semibold text-gray-900 dark:text-white break-words">{answer.value}</p>
            </div>
          ))}
        </Section>
      )}
      {basics.length > 0 && (
        <Section title="Your details">
          {basics.map((answer) => <TextAnswer key={answer.name} answer={answer} copied={copied === answer.name} onCopy={copy} />)}
        </Section>
      )}
      <button disabled={busy} onClick={() => void finish(app, 'skipped')} className="mt-6 min-h-11 w-full text-sm text-gray-500 dark:text-gray-400 underline">
        Not for me, remove it
      </button>

      <div className="fixed inset-x-0 bottom-0 z-40 border-t border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
        <div className="max-w-lg mx-auto">
          {error && <p role="alert" className="mb-2 text-sm text-red-700 dark:text-red-400">{error}</p>}
          {confirming ? (
            <>
              <p className="mb-2 text-sm text-gray-800 dark:text-gray-100">Did {app.company} show a thank-you or success message?</p>
              <div className="flex gap-2">
                <button disabled={busy} onClick={() => setConfirming(false)} className="min-h-12 flex-1 rounded-xl border border-gray-300 dark:border-slate-600 font-medium text-gray-800 dark:text-gray-100">Not yet</button>
                <button disabled={busy} onClick={() => void finish(app, 'applied')} className="min-h-12 flex-1 rounded-xl bg-green-700 font-semibold text-white">{busy ? 'Saving...' : 'Yes, it was sent'}</button>
              </div>
            </>
          ) : (
            <div className="flex gap-2">
              <button onClick={() => later(app)} className="min-h-12 flex-1 rounded-xl border border-gray-300 dark:border-slate-600 font-medium text-gray-800 dark:text-gray-100">Later</button>
              <button onClick={() => setConfirming(true)} className="min-h-12 flex-1 rounded-xl bg-green-700 font-semibold text-white">I sent it</button>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-6">
      <h2 className="font-semibold text-gray-900 dark:text-white">{title}</h2>
      <div className="mt-1 divide-y divide-gray-200 dark:divide-slate-700 border-y border-gray-200 dark:border-slate-700">{children}</div>
    </section>
  );
}

function TextAnswer({ answer, copied, onCopy }: { answer: PhoneAnswer; copied: boolean; onCopy: (answer: PhoneAnswer) => void }) {
  return (
    <div className="py-3">
      <div className="flex items-start justify-between gap-3">
        <p className="min-w-0 text-sm text-gray-600 dark:text-gray-300 break-words">{answer.label}</p>
        <button onClick={() => onCopy(answer)} aria-label={`Copy answer: ${answer.label}`}
          className={`min-h-11 min-w-20 shrink-0 rounded-lg px-3 text-sm font-semibold ${copied ? 'bg-green-700 text-white' : 'bg-gray-200 dark:bg-slate-700 text-gray-900 dark:text-white'}`}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <p className="mt-1 whitespace-pre-wrap break-words text-gray-900 dark:text-gray-100 select-text">{answer.value}</p>
    </div>
  );
}
