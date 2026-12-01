// RED tests against the real page script. HTTP is the mocked boundary.
// The suggestions response uses the agreed request_id + candidates contract.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {page, draft, confirm} = require('./helpers/page.cjs');

function suggestions(data, requestId = 'generation-001') {
  const candidates = [0, 1, 2].map(index => {
    const routine = structuredClone(data.routine);
    for (const formation of routine.formations) {
      formation.dancers = formation.dancers.filter(p => p.id !== 'Rhea');
      formation.dancers[0].x += index;
    }
    return {
      candidate_id: `candidate-${index + 1}`,
      candidate_label: `Suggestion ${index + 1}`,
      routine,
      valid: true,
      errors: [],
      score_breakdown: {
        moved_dancers: index ? routine.formations.length : 0,
        total_displacement: index * routine.formations.length,
        symmetry_error: 3 - index,
        center_displacement: index
      }
    };
  });
  return {
    request_id: requestId,
    candidates,
    requirements: {
      primary_priority: 'symmetry', secondary_priorities: [], constraints: {}
    }
  };
}

async function setup(feedbackResponse) {
  const p = page();
  const data = draft();
  await confirm(p, data);
  const posts = [];
  let generation = 0;
  p.el('missing').value = 'Rhea';
  p.el('ai-instruction').value = 'Preserve symmetry';
  p.context.fetch = async (url, options) => {
    const body = JSON.parse(options.body);
    if (url === '/api/repair-ai') {
      generation++;
      return {
        ok: true,
        json: async () => suggestions(data, `generation-00${generation}`)
      };
    }
    assert.equal(url, '/api/feedback');
    assert.equal(options.method, 'POST');
    posts.push(body);
    if (feedbackResponse) return feedbackResponse(body);
    return {
      ok: true, status: 201,
      json: async () => ({
        ...body, feedback_id: 'saved-feedback-1',
        created_at: '2026-11-19T12:00:00+00:00'
      })
    };
  };
  await p.el('ai-run').onclick();
  return {p, posts};
}

for (const [control, decision] of [['approve', 'approved'], ['reject', 'rejected']]) {
  test(`${control} saves only the selected suggestion with its original IDs`, async () => {
    const {p, posts} = await setup();
    assert.equal(p.el('layout').options.length, 3);
    p.el('layout').value = '1';
    p.el('layout').onchange();
    p.el('review-note').value = 'Better spacing for our team';

    await p.el(control).onclick();

    assert.deepEqual(posts, [{
      request_id: 'generation-001', candidate_id: 'candidate-2',
      decision, reason: 'Better spacing for our team'
    }]);
    assert.match(p.el('review-status').textContent, /server|backend/i);
    assert.match(p.el('review-status').textContent, /saved|recorded/i);
  });
}

test('generating and browsing suggestions does not submit implicit rejections', async () => {
  const {p, posts} = await setup();
  assert.equal(p.el('layout').options.length, 3);
  p.el('layout').value = '2';
  p.el('layout').onchange();
  assert.equal(posts.length, 0);
  await p.el('approve').onclick();
  assert.equal(posts.length, 1);
  assert.equal(posts[0].candidate_id, 'candidate-3');
});

test('a new generation submits the new request ID even when candidate IDs repeat', async () => {
  const {p, posts} = await setup();
  await p.el('ai-run').onclick();
  await p.el('approve').onclick();
  assert.equal(posts.length, 1);
  assert.equal(posts[0].request_id, 'generation-002');
  assert.equal(posts[0].candidate_id, 'candidate-1');
});

test('failed network save reports failure and allows the same decision to be retried', async () => {
  let attempts = 0;
  const {p, posts} = await setup(body => {
    attempts++;
    if (attempts === 1) throw Error('Network unavailable');
    return {
      ok: true, status: 200,
      json: async () => ({...body, feedback_id: 'original-record', created_at: '2026-11-19T12:00:00Z'})
    };
  });
  await p.el('approve').onclick();
  assert.equal(posts.length, 1);
  assert.match(p.el('review-status').textContent, /failed|unable|could not|unavailable/i);
  assert.equal(p.el('approve').disabled, false);

  await p.el('approve').onclick();
  assert.equal(posts.length, 2);
  assert.deepEqual(posts[1], posts[0]);
  assert.match(p.el('review-status').textContent, /server|backend/i);
  assert.match(p.el('review-status').textContent, /saved|recorded/i);
});

test('conflicting feedback displays the server error', async () => {
  const {p, posts} = await setup(() => ({
    ok: false, status: 409,
    json: async () => ({detail: 'Feedback already exists with a different decision.'})
  }));
  await p.el('reject').onclick();
  assert.equal(posts.length, 1);
  assert.match(p.el('review-status').textContent, /already exists|different decision/i);
});

test('starting feedback without a generated suggestion sends no request', async () => {
  const p = page();
  const posts = [];
  p.context.fetch = async (...args) => { posts.push(args); throw Error('Unexpected request'); };
  await p.el('approve').onclick();
  await p.el('reject').onclick();
  assert.equal(posts.length, 0);
});
