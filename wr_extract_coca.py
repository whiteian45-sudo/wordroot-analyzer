#!/usr/bin/env python3
"""Extract compact frequency rank, register distribution, and POS from COCA Frequency 60000.mdx into coca.json (local only).

Output schema (coca.json):
  { word: [best_rank, dominant_reg_code, dominant_pct, pos_csv] }
  - best_rank: int (1..60000+, minimum rank across POS entries)
  - dominant_reg_code: 'a' academic | 's' spoken | 'f' fiction | 'n' newspaper | 'm' magazine | 'b' balanced
  - dominant_pct: int (percentage 0..100 of top register; if 'b', share of highest single register)
  - pos_csv: comma-joined full POS tags ordered by frequency, e.g. "verb,noun"
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\COCA Frequency 60000\COCA Frequency 60000.mdx'

POS_CODE_MAP = {
    'n': 'noun',
    'v': 'verb',
    'j': 'adjective',
    'r': 'adverb',
    'i': 'preposition',
    'c': 'conjunction',
    'd': 'determiner',
    'p': 'pronoun',
    'a': 'article',
    'm': 'numeral',
    'u': 'interjection',
    'e': 'existential',
    't': 'infinitive',
    'x': 'negation',
}

REG_GENRES = (
    ('academic', 'a'),
    ('spoken', 's'),
    ('fiction', 'f'),
    ('newspaper', 'n'),
    ('magazine', 'm'),
)

RE_WORD = re.compile(r'<div class="word">([^<]+)</div>')
RE_BLOCK = re.compile(
    r'<span class="pos">([^<]+)</span>\s*'
    r'<span class="rank">(\d+)</span>\s*'
    r'<div class="total">(\d+)</div>\s*'
    r'<div class="table">(.*?)(?=<span class="pos">|</div><script|</script>|$)',
    re.S,
)
RE_GENRE = {
    name: re.compile(r'<div class="' + name + r'">\s*<div class="freq">(\d+)</div>', re.S)
    for name, _ in REG_GENRES
}


def iter_mdx_records(mdx_path):
    with open(mdx_path, 'rb') as f:
        hl = struct.unpack('>I', f.read(4))[0]
        hdr = f.read(hl).decode('utf-16-le', errors='ignore')
        f.read(4)
        enc = 'utf-16-le' if 'UTF-16' in hdr.upper() else 'utf-8'
        _, _, _, kb_ic, kb_sz = struct.unpack('>QQQQQ', f.read(40))
        f.read(4 + kb_ic + kb_sz)
        nrb, _, risz, _ = struct.unpack('>QQQQ', f.read(32))
        ri = f.read(risz)
        rbs = [struct.unpack('>QQ', ri[i * 16:(i + 1) * 16]) for i in range(nrb)]
        buf = b''
        sep = b'\x00\x00' if enc == 'utf-16-le' else b'\x00'
        for cs, _ in rbs:
            rc = f.read(cs)
            dec = zlib.decompress(rc[8:]) if rc[:4] == b'\x02\x00\x00\x00' else rc
            buf += dec
            while sep in buf:
                rec, buf = buf.split(sep, 1)
                if enc == 'utf-16-le' and len(rec) % 2 == 1:
                    rec += b'\x00'
                yield rec.decode(enc, errors='ignore')


def extract_coca(mdx_path):
    out = {}
    for raw in iter_mdx_records(mdx_path):
        if raw.startswith('@@@LINK='):
            continue
        mw = RE_WORD.search(raw)
        if not mw:
            continue
        hw = html.unescape(mw.group(1)).strip().lower()
        if not re.fullmatch(r"[a-z][a-z'-]*", hw):
            continue

        blocks = RE_BLOCK.findall(raw)
        if not blocks:
            continue

        senses = []
        genre_sums = {code: 0 for _, code in REG_GENRES}
        total_sum = 0
        for pos_c, rank_s, tot_s, tbl in blocks:
            rank = int(rank_s)
            tot = int(tot_s)
            pos_full = POS_CODE_MAP.get(pos_c.strip().lower(), '')
            senses.append((rank, pos_full))
            total_sum += tot
            for gname, gcode in REG_GENRES:
                gm = RE_GENRE[gname].search(tbl)
                if gm:
                    genre_sums[gcode] += int(gm.group(1))

        senses.sort(key=lambda x: x[0])
        best_rank = senses[0][0]
        pos_list = []
        for _, p in senses:
            if p and p not in pos_list:
                pos_list.append(p)

        g_total = sum(genre_sums.values()) or total_sum
        dom_code = 'b'
        dom_pct = 0
        if g_total > 0:
            top_code, top_val = max(genre_sums.items(), key=lambda kv: kv[1])
            dom_pct = int(round(top_val * 100.0 / g_total))
            if dom_pct >= 33:
                dom_code = top_code

        cur = out.get(hw)
        if not cur or best_rank < cur[0]:
            out[hw] = [best_rank, dom_code, dom_pct, ','.join(pos_list)]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'coca.json'))
    args = ap.parse_args()

    data = extract_coca(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    sz = os.path.getsize(args.out)
    print(f'Wrote {args.out}: words={len(data)}, size={sz} bytes ({sz / 1024 / 1024:.2f} MB)')
    for w in ('abandon', 'perspective', 'neurosis', 'uncomfortable', 'atheist'):
        print(' ', w, '->', data.get(w))


if __name__ == '__main__':
    main()
