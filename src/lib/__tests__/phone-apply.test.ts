import { phoneOrder, toPhoneApplication } from '../phone-apply';

const field = (over: object) => ({ name: 'n', label: 'Question', type: 'input_text', source: 'profile', value: 'x', values: [], required: true, ...over });
const row = (over: object, fields: object[] = []) => ({ id: 'a', job_title: 'Software Engineer', company_name: 'Acme', ats_type: 'ashby',
  job_url: 'https://jobs.ashbyhq.com/acme/4b14a964-094b-4bb8-9e92-d0ae183b8e1b', status: 'waiting_for_browser', prepared_data: fields, ...over });

describe('applying from a phone', () => {
  it('shows what to tap instead of an internal option id', () => {
    const app = toPhoneApplication(row({}, [field({ value: 25, values: [{ label: 'Yes', value: 25 }, { label: 'No', value: 26 }] })]));
    expect(app.answers[0]).toMatchObject({ kind: 'choice', value: 'Yes' });
    expect(app.url).toBe('https://jobs.ashbyhq.com/acme/4b14a964-094b-4bb8-9e92-d0ae183b8e1b/application');
  });
  it('asks the user when the saved value is not one of the options', () => {
    const app = toPhoneApplication(row({}, [field({ value: '2 weeks after an offer', values: [{ label: 'Yes', value: 'Yes' }] })]));
    expect(app.answers[0].kind).toBe('blank');
    expect(app.blanks).toBe(1);
  });
  it('leaves out file boxes and optional questions with no answer', () => {
    const app = toPhoneApplication(row({}, [field({ type: 'input_file', source: 'file' }), field({ value: null, required: false }),
      field({ type: 'input_file', source: 'profile', value: 'me@x.edu' })]));
    expect(app.answers).toHaveLength(0);
  });
  it('puts quick ones first, then long shots, then put-off ones', () => {
    const blank = field({ value: null });
    const order = phoneOrder([row({ id: 'later', browser_stage: 'phone_later' }), row({ id: 'ml', job_title: 'Research Engineer, ML' }),
      row({ id: 'slow' }, [blank, blank]), row({ id: 'quick' })]).map((app) => app.id);
    expect(order).toEqual(['quick', 'slow', 'ml', 'later']);
  });
});
