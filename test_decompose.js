/* 词根词缀引擎测试工具（常驻，勿删）
   用法：
   node test_decompose.js 词1 词2 ...   → 打印每个词的拆解+演变链+同根词
   node test_decompose.js --guard       → 守护清单回归（对照 guard_words.json 的期望值）
   node test_decompose.js --diff [--from <rev>] [子串] → 对比 <rev>（默认 HEAD）与当前，全量 diff 受影响词
   node test_decompose.js --audit [--brief] → 用 enhanced 的真实词源当基准，统计完整拆解/低匹配
                                        （分层报：WORD_SPLIT 预置表给出多少 / 规则引擎真拆多少，
                                          基准词源与预置表同源，混在一起算等于自己出题自己答）
   node test_decompose.js --enhanced    → 检查 enhanced 空 breakdown 词是否被误触发
   改引擎/词素表后按 --guard → --diff → --audit 的顺序跑；一键版见 回归.bat。
   注意：eval 是 const 作用域隔离，测试代码需拼进同一 eval。
*/
const fs = require('fs');
const { execSync } = require('child_process');
const DIR = __dirname;

/* 真实词性来源：直接读 ecdict.json 的 t 字段（懒加载，第一次用到 POS 时才解析）。
   这样 guard/audit 的分层解析读法与浏览器里一致，不再只靠一小张 POS 夹具。 */
let ECDICT_POS_DICT = null;
let ATLAS_POS_DICT = null;
function POS_GET(w) {
  if (!ECDICT_POS_DICT) {
    try { ECDICT_POS_DICT = JSON.parse(fs.readFileSync(DIR + '/ecdict.json', 'utf8')); }
    catch (e) { ECDICT_POS_DICT = {}; }
  }
  const t = (ECDICT_POS_DICT[w] && ECDICT_POS_DICT[w].t) || '';
  const out = [];
  if (t) {
    const re = /(?:^|[\n;；])\s*(n|vt|vi|v|a|adj|ad|adv)\./g;
    let m;
    while ((m = re.exec(t))) {
      let p = m[1];
      p = p === 'adj' ? 'a' : ((p === 'ad' || p === 'adv') ? 'adv' : ((p === 'vt' || p === 'vi') ? 'v' : p));
      if (/^(n|v|a|adv)$/.test(p) && out.indexOf(p) < 0) out.push(p);
    }
  }
  if (!out.length) {
    if (!ATLAS_POS_DICT) {
      try {
        const raw = JSON.parse(fs.readFileSync(DIR + '/atlas.json', 'utf8'));
        ATLAS_POS_DICT = (raw && raw.words) || {};
      } catch (e) { ATLAS_POS_DICT = {}; }
    }
    const ae = ATLAS_POS_DICT[w];
    if (ae && Array.isArray(ae.senses)) {
      for (const s of ae.senses) {
        const toks = String((s && s.pos) || '').toLowerCase().split(/[^a-z]+/).filter(Boolean);
        for (let p of toks) {
          p = p === 'adj' ? 'a' : ((p === 'ad' || p === 'adv') ? 'adv' : ((p === 'vt' || p === 'vi') ? 'v' : p));
          if (/^(n|v|a|adv)$/.test(p) && out.indexOf(p) < 0) out.push(p);
        }
      }
    }
  }
  return out.join('/');
}

/* core 块里的渲染函数（morphBlockHTML 等）会调用 UI 块的 gl()/EN_MODE()，
   测试环境只挂 core，得先补上这三个名字，否则查词模式直接 ReferenceError。
   测试环境固定中文模式（英文释义表 MORPH_EN 在 core 里，不受影响）。 */
const UI_SHIM = "var LANG='zh';" +
  /* 测试环境不 load ECDICT/ENHANCED，给分层解析器补一小张 POS 夹具：
     affability 这类“词典形容词 + -ity”的规则需要词性才能走通。 */
  "var POS_OF={'affable':'a','compatible':'a','usable':'a','visible':'a'," +
  "'responsible':'a','creative':'a','believable':'a','nationalize':'v','interpret':'v'," +
  "'limber':'a','premonish':'v','maidenly':'a','blandish':'v','perishable':'a'," +
  "'impoverish':'v','architect':'n','vehement':'a'};\n" +
  "function EN_MODE(){return false;}" +
  "function gl(m,zh){return zh||'';}" +
  "function langEn(s){return s;}\n";

function loadCore(content) {
  const lines = content.split('\n');
  const start = lines.findIndex(l => l.includes('<script id="core">')) + 1;
  const end = lines.findIndex((l, i) => l.trim() === '</script>' && i > start);
  return UI_SHIM + lines.slice(start, end).join('\n');
}

const args = process.argv.slice(2);
const currentCore = loadCore(fs.readFileSync(DIR + '/index.html', 'utf8'));

if (args.includes('--diff')) {
  // execSync 默认 maxBuffer 只有 1MB，而 index.html 已 2MB —— 不调大直接被 SIGTERM 掐断
  const fromIdx = args.indexOf('--from');
  const from = fromIdx >= 0 ? (args[fromIdx + 1] || 'HEAD') : 'HEAD';
  const oldCore = loadCore(execSync(`git -C "${DIR}" show ${from}:index.html`, { maxBuffer: 64 * 1024 * 1024 }).toString('utf8'));
  const dict = JSON.parse(fs.readFileSync(DIR + '/ecdict.json', 'utf8'));
  // 默认定向子串：没传子串时自动对比 git HEAD 与当前，取词根/前缀/后缀表【新增或删减】的词素当子串过滤。
  // 裸 --diff 不再全扫 75.7 万词——那是每词跑一遍 decompose 的计算开销（数据本就全在内存，换数据库提速不了）；
  // 对"仅增删词素"的改动，子串过滤是受影响词的精确超集。评分 SCORE 或拆解算法改变才牵连任意词→需全量。
  // 也可手动传子串（优先用自选）：node test_decompose.js --diff proto zoa zoo stice
  const subs = args.filter((a, i) => a !== '--diff' && i !== fromIdx && i !== fromIdx + 1);
  const tableKeys = core => {
    const load = `JSON.stringify({r:Object.keys(ROOTS),p:Object.keys(PREFIXES),s:Object.keys(SUFFIXES)})`;
    return JSON.parse(eval(core + load));
  };
  const o = tableKeys(oldCore), n = tableKeys(currentCore);
  const os = new Set([...o.r, ...o.p, ...o.s]), ns = new Set([...n.r, ...n.p, ...n.s]);
  const diffs = [...ns].filter(k => !os.has(k)).concat([...os].filter(k => !ns.has(k)));
  const sc = c => (c.match(/const SCORE\s*=\s*\{[^}]*\}/) || [''])[0];
  const scoreChanged = sc(oldCore) !== sc(currentCore);
  const useSubs = subs.length ? subs : (scoreChanged ? [] : diffs);
  const notes = subs.length ? '手动: ' + subs.join(',')
    : (scoreChanged ? '评分/算法改动→需全量' : (diffs.length ? '定向: ' + diffs.join(',') : '词素表无增减'));
  const skip = !scoreChanged && !useSubs.length;
  const ws = skip ? [] : Object.keys(dict).filter(w => w.length < 40 && /[a-z]{3}/.test(w)
    && (useSubs.length === 0 || useSubs.some(s => w.includes(s))));
  console.log(skip
    ? '词根/前缀/后缀表无增减——无结构变化可跳过；若只改了释义/词源文案，diff 不反映，可忽略。'
    : '扫描词数: ' + ws.length + ' (' + notes + ')');
  const probe = `
function sig(w) {
  const d = decompose(w);
  if (!d) return null;
  return (d.prefix ? d.prefix.m + '|' : '') + (d.roots || []).map(r => r.m).join('+') + (d.suffixes || []).map(s => '-' + s.m).join('');
}
const words = __WORDS__;
const res = {};
for (const w of words) res[w] = sig(w);
JSON.stringify(res);
`;
  const run = c => JSON.parse(eval(c + probe.replace('__WORDS__', JSON.stringify(ws))));
  const oldR = run(oldCore), newR = run(currentCore);
  const changed = [];
  for (const w of ws) if (oldR[w] !== newR[w]) changed.push({ w, old: oldR[w] || '∅', neu: newR[w] || '∅' });
  console.log('受影响词数:', changed.length);
  changed.forEach(c => console.log(c.w.padEnd(24), '[' + c.old + '] -> [' + c.neu + ']'));
} else if (args.includes('--guard')) {
  // 回归守护：对照 guard_words.json，任何词拆解变化立即报警
  const guard = JSON.parse(fs.readFileSync(DIR + '/guard_words.json', 'utf8'));
  const probe = `
function fmt(x) {
  if (!x) return null;
  let s = '';
  if (x.prefix) s += x.prefix.m + '|';
  if (x.roots) s += x.roots.map(r => r.m).join('+');
  if (x.suffixes) s += x.suffixes.map(sf => '-' + sf.m).join('');
  if (x.unknown) s += '|??' + x.unknown;
  return s;
}
const words = __WORDS__;
const res = {};
for (const w of words) {
  res[w] = { d: fmt(decompose(w)), p: fmt(partialDecompose(w)) };
}
JSON.stringify(res);
`;
  const all = {};
  for (const [cat, ws] of Object.entries(guard)) {
    if (cat === '说明') continue;
    for (const w of Object.keys(ws)) all[w] = ws[w];
  }
  const words = Object.keys(all);
  const got = JSON.parse(eval(currentCore + probe.replace('__WORDS__', JSON.stringify(words))));
  let fail = 0;
  for (const w of words) {
    const exp = all[w];
    const g = got[w];
    if (exp.d !== undefined && g.d !== exp.d) { console.log('✗', w.padEnd(14), 'decompose 期望[' + exp.d + '] 实得[' + g.d + ']'); fail++; }
    if (exp.p !== undefined && g.p !== exp.p) { console.log('✗', w.padEnd(14), 'partial 期望[' + exp.p + '] 实得[' + g.p + ']'); fail++; }
  }
  console.log(fail === 0 ? '✓ 守护清单全部通过 (' + words.length + ' 词)' : '✗ ' + fail + ' 个词回归！');
} else if (args.includes('--audit')) {
  // enhanced 全量审计：用 chain(真实词源) 当 ground truth，跑引擎拆解对比
  // 输出词素匹配率统计 + 匹配率低的词（疑似误拆），供人工复核
  const enh = JSON.parse(fs.readFileSync(DIR + '/enhanced.json', 'utf8'));
  const words = [];
  for (const [w, e] of Object.entries(enh)) {
    if (e && e.chain && e.chain.length && w.length <= 30) {
      words.push({ w, chain: e.chain.map(c => c.m).filter(m => typeof m === 'string') });
    }
  }
  const probe = `
function emorphs(w) {
  const d = decompose(w);
  if (!d) return null;
  const arr = [];
  if (d.prefix) arr.push(d.prefix.m.replace(/-.*$/, ''));
  (d.roots || []).forEach(r => arr.push(r.m));
  (d.suffixes || []).forEach(s => arr.push(s.m));
  return arr;
}
/* 组合后缀归一（2026-11-02）：引擎在 -ability/-ibility 里按层拆成 able+ity / ible+ity，
   而 enhanced 的 chain 既可能写合并形式 ability/ibility，也可能写拆开的 able/ity。
   把两边都展开成 able+ity / ible+ity 再比，避免"拆得更细"被误判成漏拆。 */
function canonSuf(arr) {
  const out = [];
  for (const x of arr) {
    if (x === 'ability') out.push('able', 'ity');
    else if (x === 'ibility') out.push('ible', 'ity');
    else if (x === 'ization') out.push('ize', 'ation');
    else if (x === 'isation') out.push('ise', 'ation');
    else out.push(x);
  }
  return out;
}
function matchRate(cms, ems) {
  const a = canonSuf(cms).map(x => String(x).toLowerCase());
  const b = canonSuf(ems).map(x => String(x).toLowerCase());
  let m = 0;
  for (const cm of a) {
    const ok = b.some(em => em === cm || (em.length >= 2 && cm.length >= 2 && (em.startsWith(cm) || cm.startsWith(em))));
    if (ok) m++;
  }
  return a.length ? m / a.length : 1;
}
const words = __WORDS__;
/* 口径分层（2026-10-15）：基准是 enhanced 的 chain，而 WORD_SPLIT（逐词切分表）正是从 chain 挖出来的，
   把它算进"引擎拆解"等于自己出题自己答。所以分开报：预置表给出多少、规则引擎真拆多少。 */
const stat = { total: 0, null: 0, partialOnly: 0, complete: 0, low: 0, table: 0, whole: 0, lowTable: 0 };
const low = [];
for (const item of words) {
  const w = item.w;
  const fromTable = own(WORD_SPLIT, w);      // 整词查表命中（decompose 第 0 步直接返回）
  const ems = emorphs(w);
  stat.total++;
  if (!ems) { stat.null++; continue; }
  const rate = matchRate(item.chain, ems);
  if (rate === 0) { stat.null++; continue; }  // 引擎词素完全对不上，当漏拆
  stat.complete++;
  if (fromTable) stat.table++;
  if (ems.length === 1 && ems[0] === w) stat.whole++;   // 整词当词根/基本词，不算真拆解
  if (rate < 0.4) {
    stat.low++;
    if (fromTable) stat.lowTable++;
    low.push(w + '  chain=[' + item.chain.join(',') + ']  引擎=[' + ems.join(',') + '] 匹配率=' + rate.toFixed(2) + (fromTable ? ' [预置表]' : ''));
  }
}
console.log('总词数:', stat.total, ' 引擎未拆出:', stat.null, ' 完整拆解:', stat.complete, ' 低匹配(<0.4):', stat.low);
console.log('  · 其中 WORD_SPLIT 预置切分表直接给出:', stat.table, '（规则引擎真拆解:', stat.complete - stat.table, '）');
console.log('  · 其中整词当词根/基本词:', stat.whole, ' · 低匹配里来自预置表:', stat.lowTable);
if (!__BRIEF__) { console.log('=== 低匹配词（疑似误拆）==='); console.log(low.join('\\n')); }
`;
  const auditOut = eval(currentCore + probe.replace('__WORDS__', JSON.stringify(words)).replace('__BRIEF__', args.includes('--brief') ? 'true' : 'false'));
  if (!args.includes('--brief')) console.log(auditOut);   // --brief 时总量已由探针打印，别再印 eval 的返回值（undefined）
} else if (args.includes('--enhanced')) {
  // execSync 默认 maxBuffer 只有 1MB，而 index.html 已 2MB —— 不调大直接被 SIGTERM 掐断
  const oldCore = loadCore(execSync(`git -C "${DIR}" show HEAD:index.html`, { maxBuffer: 64 * 1024 * 1024 }).toString('utf8'));
  const enh = JSON.parse(fs.readFileSync(DIR + '/enhanced.json', 'utf8'));
  const ws = Object.entries(enh).filter(([, e]) => !e.breakdown || !e.breakdown.length).map(([w]) => w);
  const probe = `
const words = __WORDS__;
const res = {};
for (const w of words) res[w] = enhancedMorphFallback(w) !== '';
JSON.stringify(res);
`;
  const run = c => JSON.parse(eval(c + probe.replace('__WORDS__', JSON.stringify(ws))));
  const oldR = run(oldCore), newR = run(currentCore);
  const changed = [];
  for (const w of ws) if (oldR[w] !== newR[w]) changed.push({ w, old: oldR[w], neu: newR[w] });
  console.log('enhanced 空 breakdown 词数:', ws.length, '受影响:', changed.length);
  changed.forEach(c => console.log(c.w.padEnd(24), '旧:', c.old, '-> 新:', c.neu));
} else {
  // 默认：查指定词的拆解+演变链+同根词
  const words = args.length ? args : ['triceratops'];
  const probe = `
buildIndex();
const words = __WORDS__;
for (const w of words) {
  const bd = decompose(w) || partialDecompose(w);
  let line = w.padEnd(18);
  if (!bd) line += '(无拆解)';
  else {
    line += '=> ' + (bd.prefix ? bd.prefix.m + '|' : '') + (bd.roots || []).map(r => r.m).join('+')
      + (bd.suffixes || []).map(s => '-' + s.m).join('') + (bd.unknown ? '|??' + bd.unknown : '');
    const h = morphBlockHTML(w, bd);
    const ci = h.indexOf('词源演变链');
    if (ci >= 0) {
      const clean = h.slice(ci, ci + 600).replace(/<[^>]*>/g, '');
      line += '  演变链: ' + clean.replace(/  +/g, ' ').slice(0, 130);
    }
  }
  console.log(line);
  // 同根词
  const c = findCognates(w);
  const morphs = c.morphs.map(m => m.m + '->[' + m.words.slice(0, 10).join(',') + ']').join('; ');
  const srcs = c.srcs.map(s => s.lang + s.word + '->[' + s.words.slice(0, 6).join(',') + ']').join('; ');
  if (morphs || srcs) console.log('  └ 同根: ' + (morphs + (morphs && srcs ? ' | ' : '') + srcs));
}
`;
  eval(currentCore + probe.replace('__WORDS__', JSON.stringify(words)));
}
