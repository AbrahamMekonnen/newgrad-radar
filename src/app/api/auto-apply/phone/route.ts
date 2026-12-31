import { NextRequest, NextResponse } from 'next/server';
import { createClient as createServerClient } from '@/lib/supabase/server';
import { createClient } from '@supabase/supabase-js';
import { phoneOrder } from '@/lib/phone-apply';

// Applying from a phone: phones cannot run the browser helper, so this lists
// the prepared applications with answers to copy. It never submits anything.
function admin() {
  return createClient(
    (process.env.NEXT_PUBLIC_SUPABASE_URL || 'https://placeholder.supabase.co'),
    process.env.SUPABASE_SERVICE_ROLE_KEY || (process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || 'placeholder')
  );
}

async function requireUser() {
  const supabase = await createServerClient();
  const { data: { user } } = await supabase.auth.getUser();
  return user;
}

export async function GET() {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  const db = admin();
  const dayAgo = new Date(Date.now() - 24 * 60 * 60_000).toISOString();
  const [queue, profile, sent] = await Promise.all([
    db.from('autoapply_job_queue')
      .select('id, job_title, company_name, job_url, ats_type, status, browser_stage, prepared_data')
      .eq('user_id', user.id).in('status', ['waiting_for_browser', 'waiting_for_user', 'prepared'])
      .not('prepared_data', 'is', null).order('created_at', { ascending: false }).limit(300),
    db.from('user_profiles').select('resume_url, first_name, last_name').eq('user_id', user.id).maybeSingle(),
    db.from('autoapply_job_queue').select('id', { count: 'exact', head: true })
      .eq('user_id', user.id).in('status', ['submitted', 'applied']).gte('submitted_at', dayAgo),
  ]);
  if (queue.error) return NextResponse.json({ error: 'Could not load applications' }, { status: 500 });
  return NextResponse.json({
    applications: phoneOrder(queue.data || []),
    resumeUrl: profile.data?.resume_url || null,
    resumeName: [profile.data?.first_name, profile.data?.last_name, 'Resume'].filter(Boolean).join('_').replace(/[^\w-]+/g, '_') + '.pdf',
    sentToday: sent.count || 0,
  });
}

// start: keep the laptop from opening the same form. later: give it back.
export async function POST(request: NextRequest) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  const { id, action } = await request.json().catch(() => ({}));
  if (typeof id !== 'string' || !['start', 'later'].includes(action)) {
    return NextResponse.json({ error: 'id and action required' }, { status: 400 });
  }
  const db = admin();
  const rows = db.from('autoapply_job_queue');
  const { error } = action === 'start'
    ? await rows.update({ status: 'prepared', browser_stage: 'phone', authorization_source: 'legacy' })
      .eq('id', id).eq('user_id', user.id).eq('status', 'waiting_for_browser')
    : await rows.update({ status: 'waiting_for_browser', browser_stage: 'phone_later', authorization_source: 'standing_rule' })
      .eq('id', id).eq('user_id', user.id).eq('status', 'prepared').eq('browser_stage', 'phone');
  if (error) return NextResponse.json({ error: 'Could not update' }, { status: 500 });
  return NextResponse.json({ ok: true });
}
