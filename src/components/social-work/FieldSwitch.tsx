'use client';

import { cn } from '@/lib/utils';

export type JobField = 'tech' | 'social_work';

const FIELDS: { value: JobField; label: string }[] = [
  { value: 'tech', label: 'Tech jobs' },
  { value: 'social_work', label: 'Social work jobs' },
];

export function FieldSwitch({ field, onChange }: { field: JobField; onChange: (f: JobField) => void }) {
  return (
    <div role="group" aria-label="Type of jobs" className="mb-6 inline-flex rounded-xl border border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-1">
      {FIELDS.map((f) => (
        <button
          key={f.value}
          type="button"
          aria-pressed={field === f.value}
          onClick={() => onChange(f.value)}
          className={cn(
            'min-h-[44px] rounded-lg px-4 text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
            field === f.value ? 'bg-indigo-600 text-white' : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white',
          )}
        >
          {f.label}
        </button>
      ))}
    </div>
  );
}
