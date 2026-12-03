const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {page, draft, upload, confirm, descendants} = require('./helpers/page.cjs');

function reply(data) {
  const routine = structuredClone(data.routine);
  for (const formation of routine.formations) {
    formation.dancers = formation.dancers.filter(person => person.id !== 'Rhea');
  }
  return {routine, valid: true, errors: [], alternatives: []};
}

const invalidSources = [
  ['missing formations', data => { data.formations = []; }, /at least one formation/],
  ['empty formation name', data => { data.formations[0].name = ' '; }, /needs a name/],
  ['empty dancers', data => { data.formations[0].dancers = []; }, /at least one dancer/],
  ['empty dancer ID', data => { data.formations[0].dancers[0].id = ''; }, /nonempty string ID/],
  ['duplicate dancer ID', data => { data.formations[0].dancers[1].id = 'Rhea'; }, /duplicate dancer ID/],
  ['nonnumeric position', data => { data.formations[0].dancers[0].x = 'left'; }, /finite numbers/],
  ['outside stage', data => { data.formations[0].dancers[0].x = -2; }, /outside the stage/],
];

for (const [label, change, expected] of invalidSources) {
  test(`routine validation rejects ${label}`, () => {
    const p = page();
    const source = draft().routine;
    change(source);
    assert.throws(() => p.context.validateRoutine(source), expected);
  });
}

test('generation guards explain missing routines and unconfirmed PDF imports', async () => {
  const p = page();
  await p.el('run').onclick();
  assert.match(p.el('status').textContent, /Upload and confirm/);
  await confirm(p);
  await upload(p);
  await p.el('run').onclick();
  assert.match(p.el('status').textContent, /Finish the PDF import/);
});

test('oversized PDF is rejected before uploading', async () => {
  const p = page();
  p.context.fetch = async () => { throw Error('Upload must not start'); };
  const file = new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'large.pdf');
  await p.el('pdf-upload').onchange({target: {files: [file], value: 'large.pdf'}});
  assert.match(p.el('pdf-status').textContent, /10 MB/);
});

test('malformed import responses produce a clear error', async () => {
  const p = page();
  p.context.fetch = async () => ({ok: true, json: async () => ({pages: []})});
  await p.el('pdf-upload').onchange({target: {
    files: [new File(['%PDF'], 'bad.pdf')], value: 'bad.pdf'
  }});
  assert.match(p.el('pdf-status').textContent, /unexpected PDF import response/);
});

test('PDF selection can be removed and restored before confirmation', async () => {
  const p = page();
  await upload(p);
  p.el('pdf-include').checked = false;
  p.el('pdf-include').onchange();
  assert.match(p.el('pdf-selection').textContent, /1 of 2/);
  p.el('pdf-include').checked = true;
  p.el('pdf-include').onchange();
  assert.match(p.el('pdf-selection').textContent, /2 of 2/);
});

test('bad extracted coordinates cannot be confirmed as a routine', async () => {
  const p = page();
  const data = draft();
  data.routine.formations[0].dancers[0].x = -1;
  await upload(p, data);
  p.el('pdf-confirm').onclick();
  assert.match(p.el('pdf-status').textContent, /Cannot load selected formations/);
  assert.equal(p.el('run').disabled, true);
});

test('corrupt browser history is reported and a current review remains exportable', async () => {
  const p = page();
  const data = draft();
  await confirm(p, data);
  p.context.fetch = async () => ({ok: true, json: async () => reply(data)});
  await p.el('run').onclick();
  p.context.localStorage.getItem = () => '{}';
  await p.el('approve').onclick();
  assert.match(p.el('history').children[0].textContent, /storage is unavailable/);
  assert.equal(p.el('export-review').disabled, false);
  p.el('review-note').value = 'Updated after rehearsal';
  p.el('review-note').oninput();
  assert.match(p.el('review-status').textContent, /Notes changed/);
});

test('candidate cards support selection and missing optional metrics', async () => {
  const p = page();
  const data = draft();
  await confirm(p, data);
  const response = reply(data);
  const alternate = structuredClone(response.routine);
  alternate.formations[0].dancers[0].x += 1;
  response.alternatives = [{label: 'Alternative', formation_index: 0, routine: alternate}];
  p.context.fetch = async () => ({ok: true, json: async () => response});
  await p.el('run').onclick();
  const secondCard = p.el('candidate-grid').children[1];
  secondCard.children.find(node => node.tagName === 'button').onclick();
  assert.equal(p.el('layout').value, '1');
  // Exercise the card renderer with optional precomputed metrics omitted.
  // Test presentation independently of the repair algorithms.
  vm.runInContext(`
    candidates[1].changed_assignments = undefined;
    candidates[1].total_displacement = undefined;
    candidates[1].score_breakdown = {};
    renderCandidateComparison();
  `, p.context);
  const metrics = descendants(p.el('candidate-grid').children[1]);
  assert.ok(metrics.some(node => node.textContent === '—'));
});

const invalidRepairs = [
  ['missing generation ID', response => {
    response.candidates = [{candidate_id: 'c1', routine: response.routine}];
  }, /request ID/],
  ['missing candidate ID', response => {
    response.request_id = 'g1'; response.candidates = [{routine: response.routine}];
  }, /unique candidate IDs/],
  ['colliding candidate', response => {
    response.request_id = 'g1';
    const routine = structuredClone(response.routine);
    routine.formations[0].dancers[1].x = routine.formations[0].dancers[0].x;
    routine.formations[0].dancers[1].y = routine.formations[0].dancers[0].y;
    response.candidates = [{candidate_id: 'c1', routine}];
  }, /too close/],
  ['candidate marked invalid', response => {
    response.request_id = 'g1';
    response.candidates = [{candidate_id: 'c1', routine: response.routine, valid: false}];
  }, /failed validation/],
  ['candidate movement limit', response => {
    response.request_id = 'g1'; response.requirements.constraints.max_dancers_moved = 0;
    response.routine.formations[0].dancers[0].x += 1;
    response.candidates = [{candidate_id: 'c1', routine: response.routine}];
  }, /maximum dancer changes/],
  ['invalid response contract', response => { delete response.valid; }, /unexpected repair response/],
  ['colliding primary repair', response => {
    response.routine.formations[0].dancers[1].x = response.routine.formations[0].dancers[0].x;
    response.routine.formations[0].dancers[1].y = response.routine.formations[0].dancers[0].y;
  }, /too close/],
];

for (const [label, change, expected] of invalidRepairs) {
  test(`AI workflow rejects ${label}`, async () => {
    const p = page();
    const data = draft();
    await confirm(p, data);
    const response = reply(data);
    response.requirements = {primary_priority: 'symmetry', secondary_priorities: [], constraints: {}};
    change(response);
    p.context.fetch = async () => ({ok: true, json: async () => response});
    p.el('ai-instruction').value = 'Preserve symmetry';
    await p.el('ai-run').onclick();
    assert.match(p.el('status').textContent, expected);
    assert.equal(p.el('approve').disabled, true);
  });
}

test('candidate IDs can be the display fallback when no label is provided', async () => {
  const p = page();
  const data = draft();
  await confirm(p, data);
  const response = reply(data);
  response.request_id = 'g1';
  response.requirements = {primary_priority: 'symmetry', secondary_priorities: [], constraints: {}};
  response.candidates = [{candidate_id: 'c1', routine: response.routine}];
  p.context.fetch = async () => ({ok: true, json: async () => response});
  p.el('ai-instruction').value = 'Preserve symmetry';
  await p.el('ai-run').onclick();
  assert.equal(p.el('approve').disabled, false);
  assert.equal(p.el('layout').options.length, 1);
});
