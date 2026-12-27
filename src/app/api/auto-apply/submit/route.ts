import { NextRequest, NextResponse } from 'next/server';
import { createClient as createServerClient } from '@/lib/supabase/server';
import { createClient } from '@supabase/supabase-js';

// Queue prepared application(s) for the paired browser worker. The browser
// opens the real ATS page in a visible user-side tab.
// Hosted forms return to the inbox for browser handoff and final review. Submission is
// real + irreversible, so it fires only on rows the user explicitly sends here.
const REPO = process.env.GITHUB_REPO || 'AbrahamMekonnen/newgrad-radar';

function admin() {
  return createClient(
    (process.env.NEXT_PUBLIC_SUPABASE_URL || 'https://placeholder.supabase.co'),
    process.env.SUPABASE_SERVICE_ROLE_KEY || (process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || 'placeholder')
  );
}

async function dispatch(): Promise<boolean> {
  const token = process.env.GH_DISPATCH_TOKEN;
  if (!token) return false;
  try {
    const res = await fetch(
      `https://api.github.com/repos/${REPO}/actions/workflows/autoapply.yml/dispatches`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'application/vnd.github+json',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ref: 'main', inputs: { mode: 'submit' } }),
        signal: AbortSignal.timeout(8000),
      }
    );
    return res.status === 204;
  } catch {
    return false;
  }
}

export async function POST(request: NextRequest) {
  const supabase = await createServerClient();
  const { data: { user } } = await supabase.auth.getUser();
  if (!user) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });

  const { id, all } = await request.json().catch(() => ({}));

  const db = admin();
  // A filled form is already waiting in a tab. Queueing it again would detach
  // that tab, and the extension opens only one form at a time.
  if (id && !all) {
    const { data: open } = await db.from('autoapply_job_queue').select('id')
      .eq('id', id).eq('user_id', user.id).eq('status', 'waiting_for_user').maybeSingle();
    if (open) {
      return NextResponse.json({ queued: 0, alreadyOpen: true,
        message: 'This form is already open in another tab. Check it and press Submit there, or close that tab to start over.' });
    }
  }
  let q = db.from('autoapply_job_queue')
    .update({
      status: 'waiting_for_browser',
      execution_channel: 'user_browser',
      // This authenticated Submit action is explicit authorization for the browser worker.
      authorization_source: 'direct_click',
      // Detach any earlier tab so closing it cannot cancel this new request.
      browser_device_id: null, browser_lease_id: null, browser_lease_expires_at: null,
    })
    .eq('user_id', user.id)
    .eq('status', 'prepared');
  q = all ? q : q.eq('id', id);
  if (!all && !id) return NextResponse.json({ error: 'id or all required' }, { status: 400 });

  const { data, error } = await q.select('id');
  if (error) {
    console.error('submit queue error:', error);
    return NextResponse.json({ error: 'Could not queue' }, { status: 500 });
  }

  const queued = data?.length || 0;
  const triggered = false;
  return NextResponse.json({
    queued,
    triggered,
    message: queued === 0
      ? 'Nothing to open.'
      : triggered
        ? `Checking ${queued} applications — hosted forms return here ready for browser review and submission.`
        : `Opening ${queued === 1 ? 'the form' : queued + ' forms, one at a time'} in your browser. Nothing is sent until you press Submit there.`,
  });
}
