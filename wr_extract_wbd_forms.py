#!/usr/bin/env python3
"""从本地 World Book Dictionary, 2015.mdx 提取纯结构化词形变化表（forms.json）。
仅提取 POS 与屈折变化（过去式 pt / 过去分词 pp / 现在分词 ing / 比较级 er / 最高级 est / 复数 pl），
以及不规则屈折词条指向原形的反向映射（rev），不包含释义/例句等版权正文。
生成的 forms.json 列入 .gitignore，仅限本机增强使用。
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\WBD2015\World Book Dictionary, 2015.mdx'
DIR = os.path.dirname(os.path.abspath(__file__))

BOLD_SEQ_RE = re.compile(r'(?:<b(?:\s+class="ykc")?>([^<]+)</b>)+')
TAG_RE = re.compile(r'<[^>]+>')
SKIP_LABEL_RE = re.compile(r'^(?:Archaic|Dialect|Obsolete|Chiefly|Rare|Scot\.|Informal|Nonstandard|Also|Esp\.|Sometimes)\b', re.I)


def extract_upo_chunks(raw_html):
    m = re.search(r'<div class="nek">.*?<span class="upo">(.*?)</span>', raw_html, re.S)
    if not m:
        return []
    return re.findall(r'<b(?:\s+[^>]*)?>([^<]+)</b>', m.group(1))


def resolve_hyphen_form(hw, upo_chunks, raw_form):
    if not raw_form.startswith('-'):
        return raw_form
    tail = raw_form[1:]
    if not tail:
        return ''
    hw_l = hw.lower()
    # If WBD puts a leading '-' before the full stem itself (e.g. -fierier, -freakies, -laches)
    if len(hw_l) >= 3 and tail.startswith(hw_l[:min(4, len(hw_l) - 1)]):
        return tail
    # 1) Try matching using .upo syllable chunks: pick chunk with longest common prefix with tail (tie: rightmost)
    if upo_chunks:
        chunks = [c.lower() for c in upo_chunks]
        if ''.join(chunks) == hw_l and len(chunks) >= 2:
            best_i = -1
            best_lcp = 0
            for i in range(len(chunks) - 1, -1, -1):
                c = chunks[i]
                lcp = 0
                for a, b in zip(c, tail):
                    if a == b:
                        lcp += 1
                    else:
                        break
                if i == 0 and lcp < len(c):
                    continue
                if lcp > best_lcp:
                    best_lcp = lcp
                    best_i = i
            if best_i >= 0:
                return ''.join(chunks[:best_i]) + tail
            return ''.join(chunks[:-1]) + tail
    # 2) Fallback: align first 3/2/1 letters near the end of hw
    for k in (3, 2, 1):
        if len(tail) >= k:
            idx = hw_l.rfind(tail[:k], max(1, len(hw_l) - 8))
            if idx >= 1:
                return hw_l[:idx] + tail
    return ''


def clean_word_token(s):
    s = html.unescape(s).strip()
    s = re.sub(r'[^a-zA-Z\'-]', '', s)
    return s.lower() if re.fullmatch(r'-?[a-z]+', s.lower()) else ''


def parse_yjs(hw, raw_html):
    m = re.search(r'<div class="yjs">(.*?)</div>', raw_html, re.S)
    if not m:
        return None
    yjs = m.group(1)
    # Remove pronunciation span
    yjs = re.sub(r'<span class="zxm">.*?</span>', '', yjs, flags=re.S)
    upo = extract_upo_chunks(raw_html)

    # Tokenize into pos markers, em markers, rg7 labels, bold sequences, commas, 'or'
    tok_re = re.compile(
        r'<span class="kce">(?P<pos>.*?)</span>'
        r'|<em>(?P<em>[^<]+)</em>'
        r'|<span class="rg7">(?P<rg>[^<]+)</span>'
        r'|(?P<bseq>(?:<b(?:\s+class="ykc")?>[^<]+</b>)+)'
        r'|(?P<txt>[^<]+)',
        re.S
    )

    pos_list = []
    cur_pos = None
    in_plural = False
    skip_next = False
    or_mode = False
    slots_by_pos = []  # list of (pos_tag, is_plural, [primary_form, ...])

    def append_form(pos_tag, is_pl, form):
        if or_mode and slots_by_pos and slots_by_pos[-1][0] == pos_tag and slots_by_pos[-1][1] == is_pl:
            # Keep primary (before 'or'), ignore alternative archaic/secondary variants
            return
        slots_by_pos.append((pos_tag, is_pl, form))

    for mt in tok_re.finditer(yjs):
        if mt.group('pos') is not None:
            ptxt = TAG_RE.sub('', html.unescape(mt.group('pos'))).strip().lower()
            for part in [x.strip() for x in ptxt.split(',') if x.strip()]:
                if 'verb' in part:
                    pcode = 'v'
                elif 'adjective' in part:
                    pcode = 'adj'
                elif 'adverb' in part:
                    pcode = 'adv'
                elif 'noun' in part:
                    pcode = 'n'
                else:
                    pcode = part
                if pcode not in pos_list:
                    pos_list.append(pcode)
                cur_pos = pcode
            in_plural = False
            skip_next = False
            or_mode = False
        elif mt.group('em') is not None:
            em_txt = mt.group('em').strip().lower()
            if 'plural' in em_txt:
                in_plural = True
                if 'n' not in pos_list and cur_pos is None:
                    cur_pos = 'n'
            or_mode = False
        elif mt.group('rg') is not None:
            rg_txt = mt.group('rg').strip()
            if SKIP_LABEL_RE.match(rg_txt):
                skip_next = True
        elif mt.group('bseq') is not None:
            parts = re.findall(r'<b(?:\s+[^>]*)?>([^<]+)</b>', mt.group('bseq'))
            raw_tok = html.unescape(''.join(parts)).strip()
            if skip_next:
                skip_next = False
                or_mode = False
                continue
            if raw_tok.startswith('-'):
                form = resolve_hyphen_form(hw, upo, raw_tok.lower())
            else:
                form = clean_word_token(raw_tok)
            if form and re.fullmatch(r'[a-z]{2,}', form) and form != hw:
                append_form(cur_pos or 'other', in_plural, form)
            elif form == hw and cur_pos == 'v':
                # keep identity past/pp like run->ran, run, running; put->put, put, putting
                append_form(cur_pos, in_plural, form)
            in_plural = False
            or_mode = False
        else:
            txt = mt.group('txt')
            if re.search(r'\bor\b', txt):
                or_mode = True
            else:
                or_mode = False
                if ',' in txt or '.' in txt or ';' in txt:
                    skip_next = False

    # Build structured output
    out = {}
    if pos_list:
        out['pos'] = [p for p in pos_list if p in ('n', 'v', 'adj', 'adv', 'pronoun', 'preposition', 'conjunction', 'interjection')][:4]

    v_forms = [f for p, pl, f in slots_by_pos if p == 'v' and not pl]
    adj_forms = [f for p, pl, f in slots_by_pos if p == 'adj' and not pl]
    adv_forms = [f for p, pl, f in slots_by_pos if p == 'adv' and not pl]
    pl_forms = [f for p, pl, f in slots_by_pos if pl]

    if len(v_forms) == 2:
        out['pt'], out['pp'], out['ing'] = v_forms[0], v_forms[0], v_forms[1]
    elif len(v_forms) >= 3:
        out['pt'], out['pp'], out['ing'] = v_forms[0], v_forms[1], v_forms[2]

    cmp_forms = adj_forms if len(adj_forms) >= 2 else (adv_forms if len(adv_forms) >= 2 else [])
    if len(cmp_forms) >= 2:
        out['er'], out['est'] = cmp_forms[0], cmp_forms[1]

    if pl_forms:
        out['pl'] = pl_forms[0]

    # Check if standalone entry explains itself as inflection of another headword
    # Wait: only extract clean inflected-form entry body if no own v_forms/cmp_forms/pl_forms
    return out if any(k in out for k in ('pt', 'pp', 'ing', 'er', 'est', 'pl')) else None


INFLECT_DEF_RE = re.compile(
    r'<div class="bvn">.*?<div class="l1v">\s*(?:a\s+|the\s+)?'
    r'(past tense and past participle|past tense|past participle|present participle|plural|'
    r'comparative|superlative|third person singular)\s+of\s+([a-zA-Z]{2,})',
    re.S | re.I
)


def extract_mdx(mdx_path):
    words = {}
    rev = {}
    with open(mdx_path, 'rb') as f:
        hl = struct.unpack('>I', f.read(4))[0]
        f.read(hl + 4)
        nb, ne, _, kb_ic, kb_sz = struct.unpack('>QQQQQ', f.read(40))
        f.read(4)
        info = zlib.decompress(f.read(kb_ic)[8:])
        pos, blocks = 0, []
        for _ in range(nb):
            n_ent = struct.unpack('>Q', info[pos:pos+8])[0]; pos += 8
            tl1 = struct.unpack('>H', info[pos:pos+2])[0]; pos += 2 + tl1 + 1
            tl2 = struct.unpack('>H', info[pos:pos+2])[0]; pos += 2 + tl2 + 1
            cs, ds = struct.unpack('>QQ', info[pos:pos+16]); pos += 16
            blocks.append((n_ent, cs, ds))
        kb_data = f.read(kb_sz)
        nrb, _, ri_sz, _ = struct.unpack('>QQQQ', f.read(32))
        ri_raw = f.read(ri_sz)
        rblocks = [struct.unpack('>QQ', ri_raw[i*16:(i+1)*16]) for i in range(nrb)]
        rec_base = f.tell()

        # Collect key->offset list
        key_entries = []
        kpos = 0
        for _, cs, _ in blocks:
            dec = zlib.decompress(kb_data[kpos:kpos+cs][8:])
            kpos += cs
            p = 0
            while p < len(dec):
                off = struct.unpack('>Q', dec[p:p+8])[0]; p += 8
                end = dec.find(b'\x00', p)
                k = dec[p:end].decode('utf-8', errors='replace')
                p = end + 1
                kl = k.strip().lower()
                if re.fullmatch(r'[a-z]{2,30}', kl):
                    key_entries.append((kl, off))

        # Stream record blocks sequentially (much faster!)
        offsets_by_rb = []
        cum_dec, cum_comp = 0, 0
        rb_bounds = []
        for cs, ds in rblocks:
            rb_bounds.append((cum_dec, cum_dec + ds, rec_base + cum_comp, cs))
            cum_dec += ds; cum_comp += cs

        # Sort key_entries by offset so one sequential pass reads every block once
        key_entries.sort(key=lambda x: x[1])
        rb_idx = 0
        cur_dec = None
        cur_d0, cur_d1 = -1, -1

        for kl, off in key_entries:
            while rb_idx < len(rb_bounds) and off >= rb_bounds[rb_idx][1]:
                rb_idx += 1
            if rb_idx >= len(rb_bounds):
                break
            d0, d1, fpos, cs = rb_bounds[rb_idx]
            if cur_d0 != d0:
                f.seek(fpos)
                cur_dec = zlib.decompress(f.read(cs)[8:])
                cur_d0, cur_d1 = d0, d1
            rel = off - d0
            end = cur_dec.find(b'\x00', rel)
            raw_html = (cur_dec[rel:end] if end >= 0 else cur_dec[rel:rel+4000]).decode('utf-8', errors='replace')

            parsed = parse_yjs(kl, raw_html)
            if parsed:
                if kl not in words:
                    words[kl] = parsed
                else:
                    for fk, fv in parsed.items():
                        if fk not in words[kl]:
                            words[kl][fk] = fv
            # Check direct inflection reference in definition
            im = INFLECT_DEF_RE.search(raw_html[:1500])
            if im:
                role = im.group(1).lower()
                base = im.group(2).lower()
                if base != kl and kl not in rev:
                    rev[kl] = [base, role]

    # Also build reverse hints for all irregular/parsed forms (prioritizing existing rev)
    ROLE_MAP = {'pt': '过去式', 'pp': '过去分词', 'ing': '现在分词', 'er': '比较级', 'est': '最高级', 'pl': '复数'}
    REV_MAP = {
        'past tense and past participle': '过去式/过去分词',
        'past tense': '过去式',
        'past participle': '过去分词',
        'present participle': '现在分词',
        'plural': '复数',
        'comparative': '比较级',
        'superlative': '最高级',
        'third person singular': '第三人称单数'
    }
    rev_clean = {}
    for k, (base, role) in rev.items():
        rev_clean[k] = [base, REV_MAP.get(role, role)]
    for base, info in words.items():
        for fk, label in ROLE_MAP.items():
            form = info.get(fk)
            if form and form != base and form not in rev_clean:
                rev_clean[form] = [base, label]
        # Combine label if pt == pp
        if info.get('pt') and info.get('pt') == info.get('pp'):
            pt = info['pt']
            if pt in rev_clean and rev_clean[pt][0] == base and rev_clean[pt][1] == '过去式':
                rev_clean[pt][1] = '过去式/过去分词'

    return {'meta': {'source': 'WBD2015', 'words': len(words), 'rev': len(rev_clean)}, 'words': words, 'rev': rev_clean}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'forms.json'))
    args = ap.parse_args()

    data = extract_mdx(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    print(f"Wrote {args.out}: words={data['meta']['words']}, rev={data['meta']['rev']}, size={os.path.getsize(args.out)} bytes")
    for sample in ['create', 'write', 'go', 'happy', 'big', 'child', 'study', 'stop', 'run', 'begin', 'take', 'knife']:
        print(' ', sample, '->', data['words'].get(sample))
    for rsample in ['went', 'written', 'children', 'happier', 'bigger', 'stopped', 'took']:
        print('  rev', rsample, '->', data['rev'].get(rsample))


if __name__ == '__main__':
    main()
