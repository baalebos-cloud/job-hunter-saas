// Application forms for jobs posted on Baalebos. The server re-checks everything
// (backend/app/services/application_form.py); these lists mirror it.
export const STANDARD_FIELDS = [
  ['cover_letter', 'Cover letter'],
  ['linkedin', 'LinkedIn profile'],
  ['portfolio', 'Portfolio or GitHub link'],
  ['city', 'City they live in'],
  ['experience_years', 'Years of relevant experience'],
  ['work_authorization', 'Authorised to work in a country'],
  ['sponsorship', 'Needs visa sponsorship'],
  ['notice_period', 'Notice period or start date'],
  ['expected_salary', 'Expected salary'],
  ['relocate', 'Willing to relocate'],
];
export const QUESTION_TYPES = [
  ['short_text', 'Short answer'], ['long_text', 'Paragraph'], ['yes_no', 'Yes / No'], ['single_choice', 'One choice'],
  ['multi_choice', 'Several choices'], ['number', 'Number'], ['date', 'Date'], ['url', 'Link'],
];
export const MAX_QUESTIONS = 20;
export const LEVELS = [['off', 'Off'], ['optional', 'Optional'], ['required', 'Required']];
export const CHOICE = new Set(['single_choice', 'multi_choice']);
export const ALWAYS = ['Full name', 'Email', 'Phone', 'Country', 'Resume tailored for this job'];

export const defaultApplicationForm = () => ({ standard: { cover_letter: 'optional', linkedin: 'optional' }, authorization_country: '', questions: [], knockouts: {}, auto_decline: false });

// Must-have answers (knockouts): only required yes/no, one-choice and number fields.
export const STANDARD_TYPES = { experience_years: 'number', work_authorization: 'yes_no', sponsorship: 'yes_no', relocate: 'yes_no' };
export const KNOCKOUT_TYPES = new Set(['yes_no', 'single_choice', 'number']);
export const NUMBER_LIMITS = { std_experience_years: 60 };

/** Field id -> {type, options, label} for every field that can carry a must-have answer right now. */
export function knockoutFields(form) {
  const out = {};
  Object.entries(STANDARD_TYPES).forEach(([key, type]) => {
    if (form.standard?.[key] === 'required') out[`std_${key}`] = { type, options: [], label: STANDARD_FIELDS.find(f => f[0] === key)?.[1] };
  });
  (form.questions || []).forEach((q, i) => {
    if (q.required && KNOCKOUT_TYPES.has(q.type)) {
      out[q.id] = { type: q.type, label: q.label || `Question ${i + 1}`,
        options: [...new Set((q.options || []).map(o => o.trim()).filter(Boolean))] };
    }
  });
  return out;
}

/** Drop rules for fields that are no longer required, changed type, or lost the chosen options. */
export function pruneKnockouts(form) {
  const fields = knockoutFields(form);
  const knockouts = {};
  Object.entries(form.knockouts || {}).forEach(([id, rule]) => {
    const f = fields[id];
    if (!f || !rule) return;
    if (f.type === 'yes_no' && ['yes', 'no'].includes(rule.equals)) knockouts[id] = rule;
    if (f.type === 'number' && rule.min !== undefined && rule.min !== '') knockouts[id] = rule;
    if (f.type === 'single_choice') {
      const picked = (rule.in || []).filter(o => f.options.includes(o));
      if (picked.length) knockouts[id] = { in: picked };
    }
  });
  const auto = !!form.auto_decline && Object.keys(knockouts).length > 0;
  return { ...form, knockouts, auto_decline: auto };
}
export const newId = () => `q_${Math.random().toString(36).slice(2, 10).padEnd(8, '0')}`;

/** Problems to fix before saving, mirroring the server's checks. */
export function formProblems(form) {
  const problems = [];
  if (form.standard?.work_authorization && form.standard.work_authorization !== 'off' && !form.authorization_country?.trim()) {
    problems.push('Say which country the work authorisation question is about.');
  }
  const seen = new Set();
  form.questions.forEach((q, i) => {
    const label = q.label.trim();
    if (label.length < 3) problems.push(`Question ${i + 1} needs some text.`);
    else if (seen.has(label.toLowerCase())) problems.push(`Question ${i + 1} repeats an earlier question.`);
    seen.add(label.toLowerCase());
    if (CHOICE.has(q.type) && new Set((q.options || []).map(o => o.trim().toLowerCase()).filter(Boolean)).size < 2) {
      problems.push(`Question ${i + 1} needs at least two choices.`);
    }
  });
  const fields = knockoutFields(form);
  Object.entries(form.knockouts || {}).forEach(([id, rule]) => {
    const f = fields[id];
    if (!f) return;
    if (f.type === 'number') {
      const n = Number(rule.min);
      const max = NUMBER_LIMITS[id] ?? 1e9;
      if (!Number.isFinite(n) || n <= 0 || n > max) problems.push(`"${f.label}": the must-have minimum must be above 0 and at most ${max}.`);
    }
    if (f.type === 'single_choice' && (rule.in || []).length >= f.options.length) {
      problems.push(`"${f.label}": a must-have cannot accept every choice. Untick at least one.`);
    }
  });
  return problems;
}

