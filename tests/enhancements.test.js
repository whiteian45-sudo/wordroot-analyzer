const test = require('node:test');
const assert = require('node:assert/strict');
const WR = require('../wr_enhancements.js');

test('cleanGloss strips variant annotations and noisy suffix prefixes', () => {
  assert.equal(WR.cleanGloss('看(spec的变体)', false), '看');
  assert.equal(WR.cleanGloss('形容词后缀，…性的', false), '…性的');
  assert.equal(WR.cleanGloss('名词后缀，表行为、结果', false), '行为、结果');
  assert.equal(WR.cleanGloss('noun suffix, action or result', true), 'action or result');
  assert.equal(WR.cleanGloss('拿，取 拉丁语 capere（意为“拿、取”）', false), '拿、取');
  assert.equal(WR.cleanGloss('放置 希腊语 thesis（意为“放置”或“命题”）', false), '放置');
  assert.equal(WR.cleanGloss('皇后、女皇（emperor 的阴性词——拉丁语 imperator『统治者、皇帝』的阴性形式 imperatrix）', false), '皇后、女皇');
  assert.equal(WR.cleanGloss('偏执的人（法语 bigot，旧为贬称）', false), '偏执的人');
});

test('composeNatural creates concise Chinese and English composition logic', () => {
  const bd = {
    prefix: { m: 'per', meaning: '贯穿、完全' },
    roots: [{ m: 'spect', meaning: '看(spec的变体)' }],
    suffixes: [{ m: 'ive', meaning: '形容词后缀，…性的' }]
  };
  const zh = WR.composeNatural(bd, p => p.meaning, (_, z) => z, false);
  assert.equal(zh.equation, 'per- (贯穿、完全) + spect (看) + -ive (…性的)');
  assert.match(zh.summary, /贯穿、完全 → 看 → …性的/);
  assert.doesNotMatch(zh.summary, /变体/);

  const en = WR.composeNatural(bd, () => 'through', (m) => ({ per: 'through', spect: 'look', ive: 'adj suffix, tending to' }[m]), true);
  assert.equal(en.equation, 'per- (through) + spect (look) + -ive (tending to)');
  assert.match(en.summary, /through \+ look \+ tending to/);
});

test('formatStressHint returns structured stress readout without weird spacing', () => {
  const zh = WR.formatStressHint({ 2: '二' }, 2, 'tion', false, false);
  assert.equal(zh.label, '主重音 · 倒数第 2 音节');
  assert.match(zh.note, /-tion/);

  const en = WR.formatStressHint({}, 2, '', true, true);
  assert.equal(en.label, 'Primary stress · 2nd-to-last syllable');
  assert.match(en.note, /neutral suffix/);
});

test('computeLearningStats accurately calculates FSRS mastery tiers, due count, and streak', () => {
  const now = new Date('2026-11-27T12:00:00Z').getTime();
  const history = [
    { w: 'apple', d: now - 1000, f: { s: 0, reps: 0 } },       // new + due
    { w: 'transport', d: now - 500, f: { s: 5, reps: 2 } },    // learning + due
    { w: 'perspective', d: now + 86400000 * 20, f: { s: 25, reps: 6 } } // mastered
  ];
  const study = {
    days: {
      '2026-11-25': { new: 5, review: 3, correct: 7, wrong: 1 },
      '2026-11-26': { new: 2, review: 4, correct: 5, wrong: 1 },
      '2026-11-27': { new: 3, review: 2, correct: 4, wrong: 1 }
    }
  };
  const stats = WR.computeLearningStats(history, study, now);
  assert.equal(stats.totalWords, 3);
  assert.equal(stats.newCount, 1);
  assert.equal(stats.learningCount, 1);
  assert.equal(stats.masteredCount, 1);
  assert.equal(stats.dueCount, 2);
  assert.equal(stats.streakDays, 3);
  assert.equal(stats.todayNew, 3);
  assert.equal(stats.todayReview, 2);
  assert.equal(stats.todayAcc, 80);
  assert.equal(stats.days7.length, 7);
});

test('pickDailyRoot is deterministic per date and prioritizes atlas words', () => {
  const roots = {
    spect: ['看', ['inspect', 'respect'], { lang: '拉丁语', word: 'specere' }],
    port: ['搬运', ['import', 'export'], { lang: '拉丁语', word: 'portare' }]
  };
  const morphIndex = new Map([
    ['spect', new Set(['perspective', 'spectator', 'inspect', 'unlistedword'])],
    ['port', new Set(['transport', 'portable', 'import'])]
  ]);
  const atlasWords = { perspective: {}, spectator: {}, inspect: {}, transport: {}, portable: {} };
  const a = WR.pickDailyRoot(roots, morphIndex, atlasWords, '2026-11-27');
  const b = WR.pickDailyRoot(roots, morphIndex, atlasWords, '2026-11-27');
  assert.deepEqual(a, b);
  assert.ok(a && (a.root === 'spect' || a.root === 'port'));
  assert.ok(a.words.length >= 2);
});

test('extractAtlasPos normalizes pos strings and indexAtlasWordsBatch populates indices', () => {
  assert.equal(WR.extractAtlasPos({ senses: [{ pos: 'n.' }, { pos: 'vt.' }, { pos: 'adj.' }] }), 'n/v/a');
  const morphIndex = new Map();
  const srcIndex = new Map();
  const roots = { spect: ['看', [], { lang: '拉丁语', word: 'specere' }] };
  const fakeDecompose = (w) => w === 'perspective'
    ? { prefix: { m: 'per' }, roots: [{ m: 'spect' }], suffixes: [{ m: 'ive' }] }
    : null;
  const res = WR.indexAtlasWordsBatch(
    ['perspective', 'cat', 'hello'],
    0, 10, fakeDecompose, morphIndex, srcIndex, roots, (r) => roots[r][2]
  );
  assert.equal(res.done, true);
  assert.equal(res.indexedCount, 1);
  assert.equal(morphIndex.get('spect').has('perspective'), true);
  assert.equal(morphIndex.get('per').has('perspective'), true);
  assert.equal(morphIndex.get('ive').has('perspective'), true);
  assert.equal(srcIndex.get('拉丁语\u0001specere').has('perspective'), true);
});

test('buildMorphemeHint produces clean spoiler-free hints for active recall', () => {
  const hints = WR.buildMorphemeHint({
    prefix: { m: 'trans', meaning: '横穿' },
    roots: [{ m: 'port', meaning: '搬运' }],
    suffixes: [{ m: 'ation', meaning: '名词后缀，表行为' }]
  }, p => p.meaning, (_, z) => z);
  assert.equal(hints.length, 3);
  assert.equal(hints[0].m, 'trans-');
  assert.equal(hints[1].m, 'port');
  assert.equal(hints[2].m, '-ation');
  assert.equal(hints[2].meaning, '行为');
});

test('composeNatural omits pure POS-only suffixes from literal semantic chain', () => {
  const bd = {
    prefix: { m: 'dif', meaning: '分开(dis的变体)' },
    roots: [{ m: 'fer', meaning: '携带' }],
    suffixes: [{ m: 'ent', meaning: '形容词后缀' }]
  };
  const zh = WR.composeNatural(bd, p => p.meaning, (_, z) => z, false);
  assert.equal(zh.equation, 'dif- (分开) + fer (携带) + -ent (形容词)');
  assert.match(zh.summary, /「分开 → 携带」/);
  assert.doesNotMatch(zh.summary, /形容词后缀/);
});

test('normalizeAtlasDef produces structured top-card definitions in zh and en modes', () => {
  const entry = {
    senses: [
      { pos: 'n.', zh: '观点；视角', en: 'A particular way of considering an issue.' },
      { pos: 'n.', zh: '透视法', en: 'The art of representing 3D objects on a 2D surface.' }
    ]
  };
  const zh = WR.normalizeAtlasDef(entry, false);
  assert.equal(zh.pos, 'n.');
  assert.equal(zh.zh, '观点；视角');
  assert.equal(zh.enDef, 'A particular way of considering an issue.');
  assert.equal(zh.senses.length, 2);

  const en = WR.normalizeAtlasDef(entry, true);
  assert.equal(en.pos, 'n.');
  assert.equal(en.zh, 'A particular way of considering an issue.');
  assert.equal(en.enDef, '');
  assert.equal(en.senses.length, 2);
});

test('buildAtlasCollocIndex and lookupAtlasPhrase resolve multi-word collocations', () => {
  const idx = WR.buildAtlasCollocIndex({
    perspective: { col: ['broaden your perspective｜拓宽视野', 'singleword｜忽略单词'] },
    transport: { col: ['public transport｜公共交通'] }
  });
  const hit1 = WR.lookupAtlasPhrase('  Public   Transport ', idx);
  assert.deepEqual(hit1, { phrase: 'public transport', zh: '公共交通', parent: 'transport' });
  const hit2 = WR.lookupAtlasPhrase('broaden your perspective', idx);
  assert.equal(hit2.parent, 'perspective');
  assert.equal(WR.lookupAtlasPhrase('singleword', idx), null);
});

test('isPureMorphSummary flags fallback morph-only summaries', () => {
  assert.equal(WR.isPureMorphSummary('词根 · 快乐'), true);
  assert.equal(WR.isPureMorphSummary('n. 观点；视角'), false);
});

test('resolveDerivationOrder orders prefix/suffix attachment using lexical stems and POS', () => {
  const dict = {
    comfort: { lex: 4, pos: 'n/v' },
    comfortable: { lex: 4, pos: 'a' },
    uncomfortable: { lex: 4, pos: 'a' },
    act: { lex: 4, pos: 'v/n' },
    react: { lex: 4, pos: 'v' },
    reaction: { lex: 4, pos: 'n' },
    reactionary: { lex: 3, pos: 'a/n' },
    action: { lex: 4, pos: 'n' },
    lock: { lex: 4, pos: 'v/n' },
    unlock: { lex: 3, pos: 'v' },
    lockable: { lex: 2, pos: 'a' },
    unlockable: { lex: 2, pos: 'a' },
    possible: { lex: 4, pos: 'a' },
    impossible: { lex: 4, pos: 'a' },
    possibility: { lex: 4, pos: 'n' },
    impossibility: { lex: 4, pos: 'n' },
    new: { lex: 4, pos: 'a' },
    renew: { lex: 4, pos: 'v' },
    renewable: { lex: 3, pos: 'a' },
    nonrenewable: { lex: 2, pos: 'a' }
  };
  const lex = w => (dict[w] && dict[w].lex) || 0;
  const pos = w => (dict[w] && dict[w].pos) || '';
  const sufPos = { able: ['v/n', 'a'], ible: ['v/n', 'a'], ity: ['a/n', 'n'], ion: ['v/n', 'n'], ary: ['n/v/a', 'a/n'] };

  // un + [comfort + able] (uncomfort does not exist)
  const unc = WR.resolveDerivationOrder(
    { prefix: { m: 'un' }, roots: [{ m: 'comfort' }], suffixes: [{ m: 'able' }] },
    'uncomfortable', lex, pos, sufPos
  );
  assert.equal(unc.expr, 'un- + [comfort + -able]');
  assert.deepEqual(unc.chain, ['comfort', 'comfortable', 'uncomfortable']);
  assert.equal(unc.ops.map(o => o.m).join(','), 'able,un');
  assert.equal(unc.ops[1].outermost, true);

  // [[re + act] + ion] + ary (actionary does not exist; react is verb)
  const rea = WR.resolveDerivationOrder(
    { prefix: { m: 're' }, roots: [{ m: 'act' }], suffixes: [{ m: 'ion' }, { m: 'ary' }] },
    'reactionary', lex, pos, sufPos
  );
  assert.equal(rea.expr, '[[re- + act] + -ion] + -ary');
  assert.deepEqual(rea.chain, ['act', 'react', 'reaction', 'reactionary']);
  assert.equal(rea.ops.map(o => o.m).join(','), 're,ion,ary');
  assert.equal(rea.ops[0].outermost, false);

  // [im + [poss + ible]] + ity
  const imp = WR.resolveDerivationOrder(
    { prefix: { m: 'im' }, roots: [{ m: 'poss' }], suffixes: [{ m: 'ible' }, { m: 'ity' }] },
    'impossibility', lex, pos, sufPos
  );
  assert.equal(imp.expr, '[im- + [poss + -ible]] + -ity');
  assert.deepEqual(imp.chain, ['possible', 'impossible', 'impossibility']);

  // non + [[re + new] + able]
  const nonr = WR.resolveDerivationOrder(
    { prefix: { m: 'non-re' }, roots: [{ m: 'new' }], suffixes: [{ m: 'able' }] },
    'nonrenewable', lex, pos, sufPos
  );
  assert.equal(nonr.expr, 'non- + [[re- + new] + -able]');
  assert.deepEqual(nonr.chain, ['new', 'renew', 'renewable', 'nonrenewable']);

  // unlockable: genuine dual-parse ambiguity
  const unl = WR.resolveDerivationOrder(
    { prefix: { m: 'un' }, roots: [{ m: 'lock' }], suffixes: [{ m: 'able' }] },
    'unlockable', lex, pos, sufPos
  );
  assert.ok(unl.altExpr && unl.altExpr !== unl.expr);

  // multi-suffix without prefix: [person + -al] + -ity
  const persDict = { person: 4, personal: 4, personality: 4 };
  const pers = WR.resolveDerivationOrder(
    { prefix: null, roots: [{ m: 'person' }], suffixes: [{ m: 'al' }, { m: 'ity' }] },
    'personality', w => persDict[w] || 0, pos, sufPos
  );
  assert.equal(pers.expr, '[person + -al] + -ity');
  assert.deepEqual(pers.chain, ['person', 'personal', 'personality']);

  // Do not invent spurious CVC-doubled stems like log+ia->loggia for apologia,
  // while keeping genuine CVC doubling when doubled consonant exists in targetWord
  const dblDict = { log: 3, loggia: 2, apologia: 2, forget: 4, forgettable: 3, unforgettable: 3 };
  const dblLex = w => dblDict[w] || 0;
  const apol = WR.resolveDerivationOrder(
    { prefix: { m: 'apo' }, roots: [{ m: 'log' }], suffixes: [{ m: 'ia' }] },
    'apologia', dblLex, pos, sufPos
  );
  assert.ok(!apol.chain.includes('loggia'));
  assert.ok(apol.ops.every(o => o.outStem !== 'loggia'));

  const unforg = WR.resolveDerivationOrder(
    { prefix: { m: 'un' }, roots: [{ m: 'forget' }], suffixes: [{ m: 'able' }] },
    'unforgettable', dblLex, pos, sufPos
  );
  assert.equal(unforg.expr, 'un- + [forget + -able]');
  assert.deepEqual(unforg.chain, ['forget', 'forgettable', 'unforgettable']);
});
