const {test} = require('node:test');
const assert = require('node:assert/strict');

const {
  page,
  draft,
  upload,
  confirm,
  descendants
} = require('./helpers/page.cjs');

function displayPage() {
  const p = page();
  const lookup = p.context.document.getElementById;

  // Find dynamically created preview SVGs in the existing harness.
  p.context.document.getElementById = id =>
    lookup(id) ||
    descendants(p.el('candidate-grid')).find(
      node => node.getAttribute('id') === id
    ) ||
    null;

  return p;
}

function input(rows = 4) {
  const data = draft({rows});

  data.routine.stage.grid.x_labels = [
    -4, -3, -2, -1, 0, 1, 2, 3, 4
  ];

  data.routine.stage.grid.y_labels = Array.from(
    {length: rows + 1},
    (_, index) => rows - index
  );

  for (const formation of data.routine.formations) {
    formation.dancers = [
      {id: 'Rhea', x: 7.97, y: 9.08},
      {id: 'Samanvi', x: 19.03, y: 14.08},
      {id: 'Arun', x: 27.28, y: 16.04}
    ];
  }

  return data;
}

function tooltip(p, dancer) {
  const titles = descendants(p.el('original')).filter(
    node => node.tagName === 'title'
  );

  const title = titles.find(
    node => node.textContent.startsWith(`${dancer}:`)
  );

  assert.ok(title, `Missing tooltip for ${dancer}`);
  return title.textContent;
}

test('PDF extraction table displays signed grid quarters and keeps imported positions exact', async () => {
  const p = displayPage();
  const data = input();
  const original = structuredClone(data.routine);
  data.routine.formations[1].grid = {
    ...data.routine.stage.grid,
    y: [0, 28 / 3, 56 / 3, 28],
    y_labels: [3, 2, 1, 0]
  };
  original.formations[1].grid = structuredClone(data.routine.formations[1].grid);
  await upload(p, data);

  const cells = () => p.el('pdf-dancers').children.map(
    row => row.children.map(cell => cell.textContent)
  );
  assert.deepEqual(cells(), [
    ['Rhea', '-2.25', '2.75'],
    ['Samanvi', '0', '2'],
    ['Arun', '1.75', '1.75']
  ]);

  p.el('pdf-formation').value = '1';
  p.el('pdf-formation').onchange();
  assert.deepEqual(cells()[0], ['Rhea', '-2.25', '2']);
  assert.match(p.el('pdf-coordinate-caption').textContent, /grid|quarter/i);

  p.el('pdf-confirm').onclick();
  p.el('export-source').onclick();
  const exported = JSON.parse(await [...p.blobs.values()].at(-1).text());
  assert.deepEqual(exported, original);
});

for (const [rows, expected] of [
  [4, ['(-2.25, 2.75)', '(0, 2)', '(1.75, 1.75)']],
  [3, ['(-2.25, 2)', '(0, 1.5)', '(1.75, 1.25)']]
]) {
  test(
    `tooltips use signed quarter-grid coordinates with ${rows} depth divisions`,
    async () => {
      const p = displayPage();

      await confirm(p, input(rows));

      for (const [index, name] of [
        'Rhea', 'Samanvi', 'Arun'
      ].entries()) {
        assert.ok(
          tooltip(p, name).includes(expected[index]),
          tooltip(p, name)
        );
      }

      assert.doesNotMatch(
        tooltip(p, 'Samanvi'),
        /\(-0[,)]/
      );
    }
  );
}

test('display uses the selected formation grid', async () => {
  const p = displayPage();
  const data = input();

  data.routine.formations[1].grid = {
    ...data.routine.stage.grid,
    y: [0, 28 / 3, 56 / 3, 28],
    y_labels: [3, 2, 1, 0]
  };

  await confirm(p, data);

  assert.ok(
    tooltip(p, 'Rhea').includes('(-2.25, 2.75)')
  );

  p.el('formation').value = '1';
  p.el('formation').onchange();

  assert.ok(
    tooltip(p, 'Rhea').includes('(-2.25, 2)'),
    tooltip(p, 'Rhea')
  );
});

test('missing grid labels fall back to quarter-stage-units', async () => {
  const p = displayPage();
  const data = input();

  data.routine.formations[1].grid = null;

  await confirm(p, data);

  p.el('formation').value = '1';
  p.el('formation').onchange();

  assert.ok(
    tooltip(p, 'Rhea').includes('(8, 9)'),
    tooltip(p, 'Rhea')
  );
});

async function generate(p, data) {
  await confirm(p, data);

  p.el('missing').value = 'Rhea';

  const repaired = structuredClone(data.routine);

  for (const formation of repaired.formations) {
    formation.dancers = formation.dancers.filter(
      person => person.id !== 'Rhea'
    );

    formation.dancers[0].x = 20.21;
  }

  const requests = [];

  p.context.fetch = async (url, options) => {
    assert.equal(url, '/api/repair');

    requests.push(JSON.parse(options.body));

    return {
      ok: true,
      json: async () => ({
        routine: structuredClone(repaired),
        valid: true,
        errors: [],
        alternatives: []
      })
    };
  };

  await p.el('run').onclick();

  assert.equal(p.el('approve').disabled, false);

  return {requests, repaired};
}

test('change table displays PDF grid quarters', async () => {
  const p = displayPage();

  await generate(p, input());

  const row = p.el('changes').children.find(
    item => item.children[0].textContent === 'Samanvi'
  );

  assert.ok(row);
  assert.equal(row.children[1].textContent, '(0, 2)');
  assert.equal(row.children[2].textContent, '(0.25, 2)');
});

test('formatting preserves raw coordinates and movement metrics', async () => {
  const p = displayPage();
  const data = input();
  const original = structuredClone(data.routine);

  const {requests, repaired} = await generate(p, data);

  // The backend receives the exact original coordinates.
  assert.deepEqual(requests[0].routine, original);

  p.el('export-source').onclick();

  const sourceExport = JSON.parse(
    await [...p.blobs.values()].at(-1).text()
  );

  assert.deepEqual(sourceExport, original);

  p.el('export-review').onclick();

  const reviewExport = JSON.parse(
    await [...p.blobs.values()].at(-1).text()
  );

  // Formatting cannot change original or generated layouts.
  assert.deepEqual(reviewExport.original, original);
  assert.deepEqual(reviewExport.proposal.routine, repaired);

  // Two formations each have one dancer moving 1.18 feet.
  assert.equal(reviewExport.proposal.changed_assignments, 2);
  assert.equal(reviewExport.proposal.total_displacement, 2.36);

  assert.deepEqual(data.routine, original);
});
