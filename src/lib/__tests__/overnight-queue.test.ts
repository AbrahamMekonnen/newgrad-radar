/* eslint-disable @typescript-eslint/no-explicit-any */
import { readFileSync } from 'fs';
import { join } from 'path';
import vm from 'vm';
import { webcrypto } from 'crypto';

const read = (name: string) => readFileSync(join(__dirname, '../../../extension', name), 'utf8');
const settle = () => new Promise((resolve) => setTimeout(resolve, 25));

async function start(jobCount: number) {
  const listeners: Record<string, any> = {};
  const on = (name: string) => ({ addListener: (fn: any) => { listeners[name] = fn; } });
  const area = (data: Record<string, any>) => ({ data,
    get: async (keys: any) => keys === null ? { ...data }
      : Object.fromEntries([keys].flat().filter((k: string) => k in data).map((k: string) => [k, data[k]])),
    set: async (patch: any) => { Object.assign(data, patch); },
    remove: async (keys: any) => { [keys].flat().forEach((k: string) => delete data[k]); } });
  const local = area({ deviceToken: 't', runtimeVersion: '1' }); const session = area({});
  const tabs: any[] = []; const requests: any[] = []; let handed = 0; let clock = 1_000_000;
  const context: any = { console, setTimeout: (fn: any, ms: number) => setTimeout(fn, Math.min(ms || 0, 1)), URL, Map, crypto: webcrypto, navigator: { userAgent: '' },
    Date: class extends Date { static now() { return clock; } },
    fetch: async (url: string, options: any = {}) => {
      requests.push({ url, method: options.method || 'GET', headers: options.headers, body: options.body && JSON.parse(options.body) });
      const job = !options.method && handed < jobCount ? { id: `job${++handed}`, leaseId: 'l', jobUrl: 'https://x', atsType: 'ashby', resumeFilename: 'Abraham_Mekonnen_Resume.pdf' } : null;
      return { ok: true, status: 200, json: async () => ({ job, ok: true }), headers: { get: () => 'application/pdf' }, arrayBuffer: async () => new ArrayBuffer(2) };
    },
    btoa: (v: string) => Buffer.from(v, 'binary').toString('base64'),
    chrome: { storage: { local, session }, alarms: { create() {}, onAlarm: on('alarm') }, webNavigation: { onCompleted: on('nav') },
      scripting: { executeScript: async () => [] },
      runtime: { getManifest: () => ({ version: '1' }), onInstalled: on('installed'), onStartup: on('startup'), onMessage: on('message') },
      tabs: { create: async (o: any) => { const tab = { id: tabs.length + 1, ...o }; tabs.push(tab); return tab; }, update: async () => ({}), get: async () => ({}), remove: async () => {}, onCreated: on('created'), onUpdated: on('updated'), onRemoved: on('removed') } } };
  context.globalThis = context; context.importScripts = () => vm.runInContext(read('batch-policy.js'), context);
  vm.createContext(context); vm.runInContext(read('background.js'), context); await settle();
  const say = (tabId: number, message: any) => new Promise<any>((resolve) => listeners.message(message, { tab: { id: tabId } }, resolve));
  const tick = async () => { listeners.alarm({ name: 'hireradar-poll' }); await settle(); };
  const filled = async (tabId: number) => { await say(tabId, { type: 'PROGRESS', stage: 'waiting_for_user' }); await settle(); await tick(); };
  return { tabs, requests, say, tick, filled, close: async (id: number) => { listeners.removed(id); await settle(); }, later: (ms: number) => { clock += ms; } };
}

describe('overnight queue', () => {
  it('keeps filling while forms wait, stops at the limit, and tops up when one is closed', async () => {
    const run = await start(100);
    expect(run.tabs).toHaveLength(1);
    for (let id = 1; id <= 12; id++) await run.filled(id);
    expect(run.tabs).toHaveLength(12);
    await run.tick();
    expect(run.tabs).toHaveLength(12);
    expect(run.tabs[0].active).toBe(true);
    expect(run.tabs[5].active).toBe(false);
    await run.close(3); await run.tick();
    expect(run.tabs).toHaveLength(13);
    const claim = run.requests.filter((r) => r.method === 'GET').pop();
    expect(claim.headers['X-HireRadar-Open'].split(',')).toEqual(expect.arrayContaining(['job1', 'job12']));
    expect(claim.headers['X-HireRadar-Open'].split(',')).not.toContain('job3');
    expect(run.requests.some((r) => r.body?.stage === 'submitted')).toBe(false);
  });
  it('leaves a stuck form for the user and moves on', async () => {
    const run = await start(5);
    await run.tick();
    expect(run.tabs).toHaveLength(1);
    run.later(5 * 60_000); await run.tick();
    expect(run.tabs).toHaveLength(2);
    expect(run.requests.some((r) => r.body?.id === 'job1' && r.body.stage === 'waiting_for_user')).toBe(true);
  });
  it('moves on after a form that fails', async () => {
    const run = await start(5);
    await run.say(1, { type: 'PROGRESS', stage: 'failed' }); await settle(); await run.tick();
    expect(run.tabs).toHaveLength(2);
  });
  it('names the resume after the applicant', async () => {
    const run = await start(1);
    const file = await run.say(1, { type: 'FETCH_FILE', url: 'https://jmrbyubrrpxxvotsljms.supabase.co/storage/v1/object/public/resumes/u/resume.pdf' });
    expect(file.name).toBe('Abraham_Mekonnen_Resume.pdf');
  });
});
