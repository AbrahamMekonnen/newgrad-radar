import { createHash, randomBytes } from 'crypto';
import { NextRequest, NextResponse } from 'next/server';
import { createClient } from '@supabase/supabase-js';
import { browserApplyUrl } from '@/lib/autoapply-support';
import { correctDraft } from '@/lib/draft-corrections';

function admin() {
  return createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL || 'https://placeholder.supabase.co',
    process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || 'placeholder'
  );
}
const hash = (value: string) => createHash('sha256').update(value).digest('hex');
const cors = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, PATCH, OPTIONS',
  'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-HireRadar-Version, X-HireRadar-Open',
  'Cache-Control': 'no-store',
};
const json = (body: unknown, status = 200) => NextResponse.json(body, { status, headers: cors });

// Extensions before 0.22 pressed Submit themselves. Only versions that leave the
// final Submit to the user may receive an application.
function leavesSubmitToUser(version: string | null) {
  const [major = 0, minor = 0] = String(version || '').split('.').map(Number);
  return major > 0 || minor >= 22;
}

// "abraham", "mekonnen" -> "Abraham_Mekonnen_Resume.pdf"
function resumeFilename(first?: string | null, last?: string | null) {
  const part = (value?: string | null) => String(value || '').trim().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1)).join('_');
  const name = [part(first), part(last)].filter(Boolean).join('_');
  return name ? `${name}_Resume.pdf` : undefined;
}

async function deviceFor(request: NextRequest) {
  const token = request.headers.get('authorization')?.replace(/^Bearer\s+/i, '');
  if (!token || token.length < 32) return null;
  const { data } = await admin().from('autoapply_browser_devices')
    .select('id, user_id, paused, revoked_at').eq('device_token_hash', hash(token)).maybeSingle();
  return data && !data.revoked_at ? data : null;
}

export async function OPTIONS() { return new NextResponse(null, { status: 204, headers: cors }); }

// One-time exchange: the web app creates the code; the extension receives the
// long random device credential once. The database stores only its hash.
export async function POST(request: NextRequest) {
  const { code, name } = await request.json().catch(() => ({}));
  if (typeof code !== 'string' || code.length < 20) return json({ error: 'Invalid pairing code' }, 400);
  const db = admin();
  const { data: pending } = await db.from('autoapply_browser_devices')
    .select('id, pairing_expires_at').eq('pairing_code_hash', hash(code)).maybeSingle();
  if (!pending || !pending.pairing_expires_at || new Date(pending.pairing_expires_at).getTime() < Date.now()) {
    return json({ error: 'Pairing code expired' }, 404);
  }
  const token = randomBytes(32).toString('base64url');
  const now = new Date().toISOString();
  const { error } = await db.from('autoapply_browser_devices').update({
    name: typeof name === 'string' ? name.slice(0, 100) : 'Browser helper',
    pairing_code_hash: null,
    pairing_expires_at: null,
    device_token_hash: hash(token),
    paired_at: now,
    last_seen_at: now,
  }).eq('id', pending.id).eq('pairing_code_hash', hash(code));
  if (error) return json({ error: 'Could not pair browser' }, 500);
  return json({ token, deviceId: pending.id });
}

export async function GET(request: NextRequest) {
  const device = await deviceFor(request);
  if (!device) return json({ error: 'Unpaired browser' }, 401);
  const db = admin();
  await db.from('autoapply_browser_devices').update({ last_seen_at: new Date().toISOString() }).eq('id', device.id);
  if (device.paused) return json({ paused: true, job: null });
  if (!leavesSubmitToUser(request.headers.get('x-hireradar-version'))) {
    return json({ paused: true, job: null, error: 'Update the HireRadar extension.' });
  }

  // The extension lists the forms it still has open. Keep those reserved for as
  // long as the user needs; a waiting form that is not listed lost its tab
  // (closed browser, reloaded extension), so hand it back to the inbox.
  const openIds = (request.headers.get('x-hireradar-open') || '').split(',')
    .filter((value) => /^[0-9a-f-]{36}$/i.test(value)).slice(0, 60);
  if (openIds.length) {
    await db.from('autoapply_job_queue').update({
      browser_lease_expires_at: new Date(Date.now() + 24 * 60 * 60_000).toISOString(),
    }).eq('user_id', device.user_id).eq('browser_device_id', device.id).eq('status', 'waiting_for_user').in('id', openIds);
  }
  let lost = db.from('autoapply_job_queue').update({
    status: 'prepared', authorization_source: 'legacy', browser_stage: 'tab_lost',
    browser_device_id: null, browser_lease_id: null, browser_lease_expires_at: null,
  }).eq('user_id', device.user_id).eq('browser_device_id', device.id).eq('status', 'waiting_for_user');
  if (openIds.length) lost = lost.not('id', 'in', `(${openIds.join(',')})`);
  await lost;

  const { data, error } = await db.rpc('claim_browser_autoapply_job', {
    p_user_id: device.user_id, p_device_id: device.id, p_lease_minutes: 10,
  });
  if (error) return json({ error: 'Could not claim application' }, 500);
  const row = data?.[0];
  if (!row) return json({ paused: false, job: null });
  const allFields = Array.isArray(row.prepared_data) ? row.prepared_data : [];
  const fields = allFields.filter((field: Record<string, unknown>) =>
    field.value !== null && field.value !== undefined && field.value !== '' && String(field.value).toLowerCase() !== 'unfilled')
    .map((field: Record<string, unknown>) => field.source === 'ai_drafted' && typeof field.value === 'string'
      ? { ...field, value: correctDraft(field.value) } : field);
  // claim_browser_autoapply_job only returns jobs authorized by a direct click
  // or a standing rule. Completeness is decided from the live ATS form after
  // browser-side resolution; it must not revoke the user's submit permission.
  const { data: prof } = await db.from('user_profiles')
    .select('auto_submit, first_name, last_name').eq('user_id', device.user_id).maybeSingle();
  return json({ job: {
    id: row.id,
    leaseId: row.browser_lease_id,
    jobTitle: row.job_title,
    companyName: row.company_name,
    jobUrl: browserApplyUrl(row.ats_type, row.job_url),
    atsType: row.ats_type,
    fields,
    autoSubmit: prof?.auto_submit === true,
    autoSubmitRequested: true,
    resumeFilename: resumeFilename(prof?.first_name, prof?.last_name),
  }});
}

export async function PATCH(request: NextRequest) {
  const device = await deviceFor(request);
  if (!device) return json({ error: 'Unpaired browser' }, 401);
  const { id, leaseId, stage, detail, filled, total, extensionVersion, runId } = await request.json().catch(() => ({}));
  const allowed = ['tab_opened', 'filling', 'waiting_for_user', 'submit_started', 'submitted', 'failed', 'closed_by_user'];
  if (!id || !leaseId || !allowed.includes(stage)) return json({ error: 'Invalid progress report' }, 400);
  const db = admin();
  const { data: row } = await db.from('autoapply_job_queue')
    .select('id, user_id, job_id, attempts').eq('id', id).eq('user_id', device.user_id)
    .eq('browser_device_id', device.id).eq('browser_lease_id', leaseId).maybeSingle();
  if (!row) {
    // The receipt RPC may have committed even if its HTTP response was lost.
    // Let the browser outbox reconcile that confirmed success idempotently
    // after navigation, tab closure, or a temporary network failure.
    if (stage === 'submitted') {
      const { data: existingReceipt } = await db.from('autoapply_submission_receipts')
        .select('submitted_at').eq('queue_id', id).eq('user_id', device.user_id).maybeSingle();
      if (existingReceipt) return json({ ok: true, submittedAt: existingReceipt.submitted_at, alreadyRecorded: true });
    }
    return json({ error: 'Lease expired' }, 409);
  }

  const now = new Date().toISOString();
  // A complete preflight can report many required controls. Preserve the whole
  // bounded diagnostic set so one run reveals every blocker instead of only
  // the first few fields.
  const progress = { stage, detail: String(detail || '').slice(0, 8000), filled, total, extensionVersion: String(extensionVersion || 'unknown').slice(0, 20), runId: String(runId || 'unknown').slice(0, 80), at: now };
  // Persist sanitized field outcomes separately from the latest progress blob.
  // Labels, answers, option values, and resume content are deliberately absent.
  let parsedDetail: { diagnostic?: Record<string, unknown>; diagnostics?: Record<string, unknown>[] } = {};
  try { parsedDetail = JSON.parse(String(detail || '{}')); } catch { /* plain status text */ }
  const diagnostics = [parsedDetail.diagnostic, ...(Array.isArray(parsedDetail.diagnostics) ? parsedDetail.diagnostics : [])]
    .filter((item): item is Record<string, unknown> => Boolean(item));
  if (diagnostics.length) {
    try {
      const baseRows = diagnostics.slice(0, 100).map((item) => ({
        queue_id: row.id,
        user_id: row.user_id,
        ats_type: String(item.ats || 'generic').slice(0, 40),
        event_code: String(item.code || 'unknown').slice(0, 80),
        field_key: String(item.fieldKey || '').slice(0, 160) || null,
        control_type: String(item.controlType || '').slice(0, 40) || null,
        answer_source: String(item.answerSource || '').slice(0, 40) || null,
        failure_category: String(item.category || '').slice(0, 40) || null,
        retained: typeof item.retained === 'boolean' ? item.retained : null,
        attempt: Number.isFinite(item.attempt) ? Number(item.attempt) : null,
        option_count: Number.isFinite(item.optionCount) ? Number(item.optionCount) : null,
      }));
      const enriched = baseRows.map((item) => ({
        ...item,
        run_id: String(runId || 'unknown').slice(0, 80),
        extension_version: String(extensionVersion || 'unknown').slice(0, 20),
      }));
      const { error: enrichedError } = await db.from('autoapply_field_events').insert(enriched);
      // Deploys can briefly run before migration 058 is applied. Preserve the
      // terminal outcomes without the new correlation columns during that window.
      if (enrichedError) await db.from('autoapply_field_events').insert(baseRows);
    } catch { /* migration may not be applied yet; progress must still continue */ }
  }
  if (stage === 'submitted') {
    const { data: receipt, error } = await db.rpc('record_browser_autoapply_submission', {
      p_queue_id: row.id,
      p_user_id: row.user_id,
      p_device_id: device.id,
      p_lease_id: leaseId,
    });
    if (error) return json({ error: 'Could not record submission' }, 500);
    if (!receipt?.ok) return json({ error: receipt?.error === 'lease_expired' ? 'Lease expired' : 'Could not record submission' }, 409);
    return json({ ok: true, submittedAt: receipt.submittedAt, alreadyRecorded: receipt.alreadyRecorded === true });
  }
  const terminalPostingFailure = stage === 'failed' && diagnostics.some((item) =>
    item.code === 'posting_unavailable' || item.category === 'stale_posting');
  // Try a form twice at most, then move on so it cannot hold up the rest.
  const closedPosting = stage === 'failed' && /closed or no longer|no longer exists|no longer available/i.test(String(detail || ''));
  const countsAsAttempt = stage === 'failed' && !/helper upgraded/i.test(String(detail || ''));
  const attempts = Number(row.attempts || 0) + (countsAsAttempt ? 1 : 0);
  const status = stage === 'waiting_for_user' ? 'waiting_for_user'
    : terminalPostingFailure || closedPosting ? 'expired'
    : stage === 'failed' && attempts >= 2 ? 'failed'
    : stage === 'failed' ? 'waiting_for_browser' : 'browser_filling';
  if (stage === 'closed_by_user') {
    // Back to the inbox, and not sendable again until the user asks for it.
    const { error } = await db.from('autoapply_job_queue').update({
      status: 'prepared', authorization_source: 'legacy', browser_stage: stage, browser_progress: progress,
      browser_device_id: null, browser_lease_id: null, browser_lease_expires_at: null,
    }).eq('id', row.id).eq('browser_lease_id', leaseId);
    return error ? json({ error: 'Could not update progress' }, 500) : json({ ok: true });
  }
  const { error } = await db.from('autoapply_job_queue').update({
    status, attempts, browser_stage: stage, browser_progress: progress,
    browser_lease_expires_at: stage === 'failed' ? null : new Date(Date.now() + 10 * 60_000).toISOString(),
  }).eq('id', row.id).eq('browser_lease_id', leaseId);
  return error ? json({ error: 'Could not update progress' }, 500) : json({ ok: true });
}
