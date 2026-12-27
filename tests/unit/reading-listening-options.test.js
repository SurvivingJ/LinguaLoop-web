// The comprehension test: shuffled options, and a listening test that is
// submitted only after its audio has played.
import { describe, it, expect, beforeEach } from 'vitest';
import { mount, optionOrder } from '../../static/js/session/players/reading_listening.js';

const payload = () => ({
  test_data: { id: 't1', title: 'T', language: 'zh', transcript: '他来了。', audio_url: 'a.mp3' },
  questions_data: [{ id: 'q1', question_text: 'Q', choices: ['A1', 'B2', 'C3', 'D4'] }],
});
const tick = () => new Promise((r) => setTimeout(r, 0));

async function open(type) {
  const box = document.createElement('div');
  document.body.replaceChildren(box);
  const player = mount(box, {
    item: { slug: 's', test_type: type },
    payload: payload(),
    sentences: false,
    onComplete() {},
  });
  for (let i = 0; i < 5; i++) await tick();
  return { box, player };
}

describe('optionOrder', () => {
  it('is a permutation and moves the first option around', () => {
    const firsts = new Set();
    for (let i = 0; i < 200; i++) {
      const o = optionOrder(4);
      expect([...o].sort()).toEqual([0, 1, 2, 3]);
      firsts.add(o.indexOf(0));
    }
    expect(firsts.size).toBe(4);
  });
});

describe('comprehension player', () => {
  beforeEach(() => {
    window.LinguaLanguages = window.LinguaLanguages || { codeOf: (c) => c, hasFeature: () => false };
  });

  it('letters follow the shown order and every option is offered once', async () => {
    const { box, player } = await open('reading');
    const opts = [...box.querySelectorAll('.answer-option')];
    expect(opts.map((o) => o.dataset.choice).sort()).toEqual(['A1', 'B2', 'C3', 'D4']);
    expect(opts.map((o) => o.querySelector('.ld-opt__key').textContent)).toEqual([
      'A',
      'B',
      'C',
      'D',
    ]);
    opts[0].click();
    expect(box.querySelector('#submitBtn').disabled).toBe(false);
    player.destroy();
  });

  it('keeps a listening test locked until its audio plays', async () => {
    const { box, player } = await open('listening');
    box.querySelector('.answer-option').click();
    const submit = box.querySelector('#submitBtn');
    expect(submit.disabled).toBe(true);
    expect(box.querySelector('#progressText').textContent).toContain('Play the audio');
    box.querySelector('audio').dispatchEvent(new Event('playing'));
    expect(submit.disabled).toBe(false);
    player.destroy();
  });

  it('does not lock the learner out when the audio cannot load', async () => {
    const { box, player } = await open('listening');
    box.querySelector('.answer-option').click();
    box.querySelector('audio').dispatchEvent(new Event('error'));
    expect(box.querySelector('#submitBtn').disabled).toBe(false);
    player.destroy();
  });
});
