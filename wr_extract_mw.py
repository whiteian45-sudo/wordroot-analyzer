#!/usr/bin/env python3
"""Extract compact POS, derived run-on forms (<URE>), and synonym refs (<SYNREF>)
from Merrian Webster Advanced Learners (2013).mdx into mw.json (local only).

Output schema (mw.json):
  {
    word: {
      "p": ["verb", ...],     # Normalized full English POS
      "u": ["abundantly"],    # Derived run-on forms (optional)
      "s": ["plentiful"]      # Synonym cross-refs (optional)
    }
  }
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\Merrian Webster Advanced Learners_new\Merrian Webster Advanced Learners_new.mdx'

POS_NORM = {
    'n': 'noun', 'noun': 'noun',
    'v': 'verb', 'vb': 'verb', 'verb': 'verb',
    'adj': 'adjective', 'adjective': 'adjective',
    'adv': 'adverb', 'adverb': 'adverb',
    'prep': 'preposition', 'preposition': 'preposition',
    'conj': 'conjunction', 'conjunction': 'conjunction',
    'pron': 'pronoun', 'pronoun': 'pronoun',
    'interj': 'interjection', 'interjection': 'interjection',
    'det': 'determiner', 'determiner': 'determiner',
    'abbr': 'abbreviation',
    'prefix': 'prefix', 'suffix': 'suffix',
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


def clean_tok(s):
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s).replace('\u00b7', '').replace('·', '').strip().lower()
    return s


def extract_mw(mdx_path):
    out = {}
    for raw in iter_mdx_records(mdx_path):
        if raw.startswith('@@@LINK='):
            continue
        # Main headword sits in <h-w>...</h-w> or first <SPAN style="...">...</SPAN>
        hm = re.search(r'<h-w>(.*?)</h-w>|<SPAN style="[^"]*border-bottom[^"]*">(.*?)</SPAN>', raw[:600], re.I | re.S)
        if not hm:
            continue
        hw = clean_tok(hm.group(1) or hm.group(2) or '')
        if not re.fullmatch(r"[a-z][a-z'-]{1,40}", hw):
            continue

        # Primary POS (before <DRO>/<URO> sub-entries)
        main_head = re.split(r'<DRO>|<URO>', raw, maxsplit=1)[0]
        pos_list = []
        for pm in re.finditer(r'<g-r>([^<]+)</g-r>', main_head[:800], re.I):
            for tok in re.split(r'[,/\s]+', pm.group(1).strip().lower()):
                norm = POS_NORM.get(tok.strip('.'))
                if norm and norm not in pos_list:
                    pos_list.append(norm)

        # Derived run-ons (<URE>...</URE>)
        uro_list = []
        for um in re.finditer(r'<URE>([^<]+)</URE>', raw, re.I):
            uw = clean_tok(um.group(1))
            if uw != hw and re.fullmatch(r"[a-z]{2,40}", uw) and uw not in uro_list:
                uro_list.append(uw)

        # Synonym refs (<SYNREF>...)
        syn_list = []
        for sm in re.finditer(r'<SYNREF>(.*?)</SYNREF>', raw, re.I | re.S):
            st = re.sub(r'<[^>]+>', ' ', sm.group(1))
            st = re.sub(r'\bsynonyms?\b|\bsee\b', ' ', st, flags=re.I)
            for sw in re.findall(r'\b[a-z]{3,25}\b', st.lower()):
                if sw != hw and sw not in syn_list:
                    syn_list.append(sw)

        if not pos_list and not uro_list and not syn_list:
            continue

        cur = out.setdefault(hw, {})
        if pos_list:
            p0 = cur.setdefault('p', [])
            for p in pos_list:
                if p not in p0:
                    p0.append(p)
        if uro_list:
            u0 = cur.setdefault('u', [])
            for u in uro_list:
                if u not in u0 and len(u0) < 8:
                    u0.append(u)
        if syn_list:
            s0 = cur.setdefault('s', [])
            for s in syn_list:
                if s not in s0 and len(s0) < 6:
                    s0.append(s)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'mw.json'))
    args = ap.parse_args()

    data = extract_mw(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    sz = os.path.getsize(args.out)
    print(f'Wrote {args.out}: words={len(data)}, size={sz} bytes ({sz / 1024 / 1024:.2f} MB)')
    for w in ('abandon', 'abundant', 'neurosis', 'atheistic', 'unexplained'):
        print(' ', w, '->', json.dumps(data.get(w), ensure_ascii=False))


if __name__ == '__main__':
    main()
