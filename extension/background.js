importScripts('batch-policy.js');
const DEFAULT_ORIGIN = 'https://newgrad-radar.vercel.app';
const POLL_ALARM = 'hireradar-poll';
const EXTENSION_VERSION = chrome.runtime.getManifest().version;
const currentByTab = new Map();
const stored = () => chrome.storage.local.get(['origin', 'deviceToken', 'paused', 'canaryCompleted', 'canaryFailed', 'watch']);
const api = async (path, options = {}) => {
  const state = await stored();
  if (!state.deviceToken) throw new Error('Browser helper is not connected.');
  const response = await fetch((state.origin || DEFAULT_ORIGIN) + path, {
    ...options,
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + state.deviceToken, 'X-HireRadar-Version': EXTENSION_VERSION, ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || ('HireRadar returned ' + response.status));
  return data;
};
const report = async (job, stage, extra = {}) => api('/api/auto-apply/browser/device', {
  method: 'PATCH', body: JSON.stringify({ id: job.id, leaseId: job.leaseId, stage, extensionVersion: EXTENSION_VERSION, runId: job.runId, ...extra }),
});
const receiptKey = (job) => 'receipt:' + job.id;
const queueReceipt = async (job) => chrome.storage.local.set({
  [receiptKey(job)]: { job, confirmedAt: Date.now(), attempts: 0 },
});
const clearReceipt = async (job) => chrome.storage.local.remove(receiptKey(job));
let receiptFlushRunning = false;
const flushPendingReceipts = async () => {
  if (receiptFlushRunning) return;
  receiptFlushRunning = true;
  try {
    const items = await chrome.storage.local.get(null);
    const pending = Object.entries(items).filter(([key]) => key.startsWith('receipt:'));
    for (const [key, entry] of pending) {
      const job = entry?.job;
      if (!job?.id || !job?.leaseId) { await chrome.storage.local.remove(key); continue; }
      try {
        await report(job, 'submitted');
        await chrome.storage.local.remove(key);
      } catch {
        await chrome.storage.local.set({ [key]: { ...entry, attempts: Number(entry?.attempts || 0) + 1, lastAttemptAt: Date.now() } });
      }
    }
  } finally { receiptFlushRunning = false; }
};
// Process up to 50 authorized applications while limiting the browser to seven
// active ATS tabs. One application-specific failure must not stop the cohort.
const CAMPAIGN_SIZE = 50;
const MAX_CONCURRENT = 7;
const adaptiveCapacity = (state = {}) => HireRadarBatchPolicy.capacity(state, MAX_CONCURRENT);
// Companies see this file name, so it carries the applicant's name.
const resumeNameFor = async (tabId) => {
  if (!tabId) return '';
  const stored = await chrome.storage.session.get('job:' + tabId);
  return (currentByTab.get(tabId) || stored['job:' + tabId])?.resumeFilename || '';
};
const managedJobs = async () => {
  const items = await chrome.storage.session.get(null);
  const jobs = new Map(Object.entries(items).filter(([key]) => key.startsWith('job:')).map(([, job]) => [job.id, job]));
  for (const job of currentByTab.values()) if (!jobs.has(job.id)) jobs.set(job.id, job);
  return [...jobs.values()];
};
// A form that never reports back must not hold up the others. Leave its tab
// open for the user and carry on.
const STUCK_AFTER_MS = 4 * 60_000;
const releaseStuck = async () => {
  for (const [tabId, job] of [...currentByTab]) {
    if (Date.now() - Number(job.openedAt || Date.now()) < STUCK_AFTER_MS) continue;
    currentByTab.delete(tabId);
    await chrome.storage.session.set({ ['job:' + tabId]: { ...job, waitingForUser: true } });
    await report(job, 'waiting_for_user', { detail: 'This form took too long to fill. Finish it in its tab.' }).catch(() => undefined);
  }
};
let pollRunning = false;
async function poll() {
  if (pollRunning) return;
  pollRunning = true;
  try {
    const state = await stored();
    if (!state.deviceToken || state.paused) return;
    // Filled forms wait in their tabs for the user. Keep filling others in the
    // background until enough are waiting, then top up as the user sends them.
    const managed = await managedJobs();
    const waiting = managed.filter((job) => job.waitingForUser).length;
    if (waiting >= HireRadarBatchPolicy.MAX_WAITING) return;
    await releaseStuck();
    const watching = state.watch !== false && waiting === 0;
    const capacity = Math.min(adaptiveCapacity(state), HireRadarBatchPolicy.MAX_WAITING - waiting);
    const batchState = await chrome.storage.session.get('batchClaimCount');
    let batchClaimCount = Number(batchState.batchClaimCount || 0);
    // Do not remain silently idle after completing a 50-job window. Start the
    // next authorized window only after all active ATS tabs have terminated.
    if (HireRadarBatchPolicy.shouldRollover(batchClaimCount, currentByTab.size, CAMPAIGN_SIZE)) {
      batchClaimCount = 0;
      await chrome.storage.session.set({ batchClaimCount });
    }
    while (currentByTab.size < capacity && batchClaimCount < CAMPAIGN_SIZE) {
      const data = await api('/api/auto-apply/browser/device', {
        headers: { 'X-HireRadar-Open': (await managedJobs()).map((job) => job.id).join(',') || 'none' },
      });
      if (!data.job) break;
      const job = { ...data.job, runId: crypto.randomUUID(), openedAt: Date.now() };
      try {
        const tab = await chrome.tabs.create({ url: job.jobUrl, active: watching });
        if (!tab.id) throw new Error('Could not create ATS tab.');
        // Keep the browser from unloading a filled form overnight.
        await chrome.tabs.update(tab.id, { autoDiscardable: false }).catch(() => undefined);
        currentByTab.set(tab.id, job);
        batchClaimCount += 1;
        await chrome.storage.session.set({ ['job:' + tab.id]: job, batchClaimCount });
        await report(job, 'tab_opened');
      } catch (error) {
        await report(job, 'failed', { detail: 'Could not open the ATS tab: ' + error.message }).catch(() => undefined);
      }
    }
  } catch (error) {
    console.warn('HireRadar poll failed:', error);
  } finally {
    pollRunning = false;
  }
}
chrome.runtime.onInstalled.addListener(async () => {
  chrome.alarms.create(POLL_ALARM, { periodInMinutes: 1 });
  // Unpacked-extension reloads preserve session storage and existing ATS tabs.
  // Clear only tabs created and tracked by this helper so each update starts
  // with the current content script. Ordinary browser tabs are never touched.
  await new Promise((resolve) => setTimeout(resolve, 150));
  const items = await chrome.storage.session.get(null);
  const managedKeys = Object.keys(items).filter((key) => key.startsWith('job:'));
  const managedTabs = managedKeys.map((key) => Number(key.slice(4))).filter(Number.isFinite);
  currentByTab.clear();
  if (managedKeys.length) await chrome.storage.session.remove(managedKeys);
  await chrome.storage.session.set({ batchClaimCount: 0 });
  await Promise.allSettled(managedTabs.map((tabId) => chrome.tabs.remove(tabId)));
  void poll();
});
chrome.runtime.onStartup.addListener(() => {
  chrome.alarms.create(POLL_ALARM, { periodInMinutes: 1 }); void poll();
});
chrome.alarms.onAlarm.addListener((alarm) => { if (alarm.name === POLL_ALARM) { void flushPendingReceipts(); void poll(); } });
chrome.webNavigation.onCompleted.addListener(async (details) => {
  if (details.frameId === 0 || !/^https:\/\/job-boards\.greenhouse\.io\/embed\/job_app/i.test(details.url || '')) return;
  const result = await chrome.storage.session.get('job:' + details.tabId);
  const job = currentByTab.get(details.tabId) || result['job:' + details.tabId];
  if (!job || String(job.atsType).toLowerCase() !== 'greenhouse') return;
  try {
    await chrome.scripting.executeScript({
      target: { tabId: details.tabId, frameIds: [details.frameId] },
      files: ['ats-recipes.js', 'ats-adapters.js', 'execution-contract.js', 'combobox-interaction.js', 'content.js'],
    });
  } catch (error) {
    await report(job, 'failed', { detail: 'Could not attach to the embedded Greenhouse form: ' + error.message }).catch(() => undefined);
  }
});
chrome.tabs.onCreated.addListener(async (tab) => {
  if (!tab.id || !tab.openerTabId) return;
  const result = await chrome.storage.session.get('job:' + tab.openerTabId);
  const job = currentByTab.get(tab.openerTabId) || result['job:' + tab.openerTabId];
  if (!job) return;
  currentByTab.delete(tab.openerTabId);
  await chrome.storage.session.remove('job:' + tab.openerTabId);
  currentByTab.set(tab.id, job);
  await chrome.storage.session.set({ ['job:' + tab.id]: job });
});
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.status !== 'complete') return;
  const result = await chrome.storage.session.get('job:' + tabId);
  const job = currentByTab.get(tabId) || result['job:' + tabId];
  if (!job) return;
  const currentUrl = String(changeInfo.url || tab.url || '');
  if (/community\.workday\.com\/invalid-url/i.test(currentUrl)) {
    currentByTab.delete(tabId);
    await chrome.storage.session.remove('job:' + tabId);
    await report(job, 'failed', { detail: JSON.stringify({
      message: 'The Workday posting redirected to its invalid/expired-job page.',
      diagnostic: { code: 'posting_unavailable', ats: 'workday', category: 'stale_posting' },
    }) }).catch(() => undefined);
    void poll();
    return;
  }
  try {
    await chrome.scripting.executeScript({ target: { tabId }, files: ['ats-recipes.js', 'ats-adapters.js', 'execution-contract.js', 'combobox-interaction.js', 'content.js'] });
  } catch (error) {
    await report(job, 'failed', { detail: 'Could not start the ATS page helper: ' + error.message }).catch(() => undefined);
  }
});
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const result = await chrome.storage.session.get('job:' + tabId);
  const job = currentByTab.get(tabId) || result['job:' + tabId];
  currentByTab.delete(tabId);
  await chrome.storage.session.remove('job:' + tabId);
  if (job) {
    const pending = await chrome.storage.local.get(receiptKey(job));
    if (pending[receiptKey(job)]) void flushPendingReceipts();
    else if (job.waitingForUser) await report(job, 'closed_by_user', { detail: 'You closed this application without sending it.' }).catch(() => undefined);
    else await report(job, 'failed', { detail: 'ATS tab closed before confirmed submission.' }).catch(() => undefined);
  }
  void poll();
});
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  (async () => {
    if (message.type === 'PAIR') {
      const origin = String(message.origin || DEFAULT_ORIGIN).replace(/\/$/, '');
      const response = await fetch(origin + '/api/auto-apply/browser/device', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: message.code, name: navigator.userAgent.includes('Edg/') ? 'Edge helper' : 'Chrome helper' }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || 'Pairing failed');
      await chrome.storage.local.set({ origin, deviceToken: data.token, deviceId: data.deviceId, paused: false });
      void poll(); return { ok: true };
    }
    if (message.type === 'SET_PAUSED') {
      await chrome.storage.local.set({ paused: !!message.paused });
      if (!message.paused) void poll();
      return { ok: true };
    }
    if (message.type === 'SET_WATCH') {
      await chrome.storage.local.set({ watch: !!message.watch });
      void poll();
      return { ok: true };
    }
    if (message.type === 'STATUS') {
      const state = await stored();
      const batch = await chrome.storage.session.get('batchClaimCount');
      return { ...state, activeCount: currentByTab.size, capacity: adaptiveCapacity(state),
        campaignClaimed: Number(batch.batchClaimCount || 0), campaignSize: CAMPAIGN_SIZE };
    }
    if (message.type === 'PAGE_READY') {
      const tabId = sender.tab?.id;
      if (!tabId) return { job: null };
      const result = await chrome.storage.session.get('job:' + tabId);
      const job = currentByTab.get(tabId) || result['job:' + tabId] || null;
      if (job) await report(job, 'filling');
      return { job };
    }
    if (message.type === 'FETCH_FILE') {
      const fileUrl = new URL(message.url);
      if (fileUrl.hostname !== 'jmrbyubrrpxxvotsljms.supabase.co' || !fileUrl.pathname.includes('/storage/v1/object/public/resumes/')) {
        throw new Error('File URL is outside the configured résumé storage.');
      }
      const response = await fetch(fileUrl.href);
      if (!response.ok) throw new Error('Could not download the stored résumé.');
      const bytes = new Uint8Array(await response.arrayBuffer());
      let binary = '';
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      return {
        data: btoa(binary),
        type: response.headers.get('content-type') || 'application/pdf',
        name: await resumeNameFor(sender.tab?.id) || decodeURIComponent(fileUrl.pathname.split('/').pop() || 'resume.pdf'),
      };
    }
    if (message.type === 'SET_MAIN_WORLD_VALUE') {
      const tabId = sender.tab?.id;
      if (!tabId) return { ok: false, reason: 'missing_tab' };
      const target = sender.documentId
        ? { tabId, documentIds: [sender.documentId] }
        : { tabId, frameIds: [Number.isInteger(sender.frameId) ? sender.frameId : 0] };
      const [{ result } = {}] = await chrome.scripting.executeScript({
        target,
        world: 'MAIN',
        args: [{ id: message.elementId, name: message.elementName, ariaLabel: message.ariaLabel, value: message.value }],
        func: ({ id, name, ariaLabel, value }) => {
          const escaped = (input) => globalThis.CSS?.escape ? CSS.escape(String(input)) : String(input).replace(/["\\]/g, '\\$&');
          const element = (id && document.getElementById(id))
            || (name && document.querySelector(`[name="${escaped(name)}"]`))
            || (ariaLabel && document.querySelector(`[aria-label="${escaped(ariaLabel)}"]`));
          if (!(element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement)) {
            return { ok: false, reason: 'element_not_found', id, name, ariaLabel };
          }
          element.focus({ preventScroll: true });
          const proto = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
          const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
          if (setter) setter.call(element, String(value)); else element.value = String(value);
          try {
            element.dispatchEvent(new InputEvent('input', { bubbles: true, composed: true, inputType: 'insertText', data: String(value) }));
          } catch {
            element.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
          }
          element.dispatchEvent(new Event('change', { bubbles: true }));
          // Background tabs get no animation frames, so wait on a timer.
          return new Promise((resolve) => setTimeout(() => {
            const retained = String(element.value) === String(value);
            if (retained) element.blur();
            resolve({ ok: retained, reason: retained ? '' : 'value_not_retained', actual: String(element.value) });
          }, 60));
        },
      });
      return result && typeof result === 'object' ? result : { ok: result === true, reason: 'no_result' };
    }
    if (message.type === 'RESOLVE_FIELDS') {
      const tabId = sender.tab?.id;
      if (!tabId) return { answers: [], needsUser: [] };
      const result = await chrome.storage.session.get('job:' + tabId);
      const job = currentByTab.get(tabId) || result['job:' + tabId];
      if (!job) return { answers: [], needsUser: [] };
      return api('/api/auto-apply/browser/resolve', {
        method: 'POST', body: JSON.stringify({
          jobId: job.id,
          planId: message.planId,
          fields: message.fields,
          fastOnly: message.fastOnly === true,
        }),
      });
    }    if (message.type === 'PROGRESS') {
      const tabId = sender.tab?.id;
      if (!tabId) return { ok: false };
      const keys = ['job:' + tabId, 'submitted:' + tabId];
      const result = await chrome.storage.session.get(keys);
      const job = currentByTab.get(tabId) || result['job:' + tabId];
      // Greenhouse can navigate to its success page before the original
      // content script receives our acknowledgement. That new page reports the
      // same success; accept it when this tab already has a recorded receipt.
      if (!job) return message.stage === 'submitted' && !!result['submitted:' + tabId]
        ? { ok: true, alreadySubmitted: true } : { ok: false };
      if (message.stage === 'submitted') await queueReceipt(job);
      await report(job, message.stage, message.detail || {});
      if (message.stage === 'submitted') {
        await clearReceipt(job);
        await chrome.storage.session.set({ ['submitted:' + tabId]: { jobId: job.id, at: Date.now() } });
        currentByTab.delete(tabId);
        await chrome.storage.session.remove('job:' + tabId);
      } else if (message.stage === 'waiting_for_user') {
        // Keep the tab-to-job record so a later manual completion can still be
        // recorded, but mark it terminal for capacity accounting. A Manifest
        // V3 worker restart must not restore old waiting tabs as active work.
        currentByTab.delete(tabId);
        await chrome.storage.session.set({ ['job:' + tabId]: { ...job, waitingForUser: true } });
      } else if (message.stage === 'failed') {
        currentByTab.delete(tabId);
        await chrome.storage.session.remove('job:' + tabId);
      }
      if (['submitted', 'waiting_for_user', 'failed'].includes(message.stage)) {
        const canary = await chrome.storage.local.get(['canaryCompleted', 'canaryFailed']);
        await chrome.storage.local.set(HireRadarBatchPolicy.outcome(canary, message.stage));
        const { watch } = await stored();
        // Leave the confirmation page on screen for a moment while watching.
        if (watch === false) void poll(); else setTimeout(() => void poll(), 6000);
      }
      return { ok: true };
    }
    return { ok: false };
  })().then(sendResponse).catch((error) => sendResponse({ ok: false, error: error.message }));
  return true;
});
void (async () => {
  const version = chrome.runtime.getManifest().version;
  const local = await chrome.storage.local.get(['runtimeVersion']);
  const items = await chrome.storage.session.get(null);
  const managed = Object.entries(items).filter(([key]) => key.startsWith('job:'));

  // Reloading an unpacked extension restarts its worker but can preserve the
  // session entries and tabs created by the previous version. Never restore
  // old content scripts after an upgrade: close only HireRadar-managed tabs,
  // clear their session records, and let their expired leases return safely.
  if (local.runtimeVersion !== version) {
    const keys = managed.map(([key]) => key);
    const tabs = keys.map((key) => Number(key.slice(4))).filter(Number.isFinite);
    // Release every prior-version lease before removing its tab record. If the
    // record is deleted first, onRemoved cannot identify the job and the queue
    // remains blocked until the lease expires.
    await Promise.allSettled(managed.map(([, job]) => report(job, 'failed', {
      detail: 'Browser helper upgraded to ' + version + '; restarting this application with the current runtime.',
    })));
    if (keys.length) await chrome.storage.session.remove(keys);
    await chrome.storage.session.set({ batchClaimCount: 0 });
    await Promise.allSettled(tabs.map((tabId) => chrome.tabs.remove(tabId)));
    await chrome.storage.local.set({ runtimeVersion: version, canaryCompleted: 0, canaryFailed: false });
  } else {
    for (const [key, job] of managed) {
      const tabId = Number(key.slice(4));
      try {
        await chrome.tabs.get(tabId);
        if (!job?.waitingForUser) currentByTab.set(tabId, job);
      } catch {
        await chrome.storage.session.remove(key);
        await report(job, 'failed', { detail: 'ATS tab no longer exists.' }).catch(() => undefined);
      }
    }
  }
  void flushPendingReceipts();
  void poll();
})();
