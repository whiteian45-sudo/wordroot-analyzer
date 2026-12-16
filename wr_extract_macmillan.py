#!/usr/bin/env python3
"""Extract compact learner error warnings (Get it right), structured Collocations, and POS
from Macmillan English Dictionary 2nd Edition.mdx into macmillan.json (local only).

Output schema (macmillan.json):
  {
    word: {
      "p": ["noun", ...],                     # POS tags (optional)
      "g": [ { "rule": "...", "bad": "...", "ok": "..." }, ... ],  # Get it right warnings (optional, max 2)
      "c": [ { "rel": "...", "w": [...] }, ... ]                   # Collocation groups (optional, max 5)
    }
  }
Only extracts entries that contain Get it right warnings and/or Collocations (plus POS metadata).
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\Macmillan English Dictionary for Advanced Learners\Macmillan English Dictionary for Advanced Learners.mdx'

POS_ALLOW = {
    'noun', 'verb', 'adjective', 'adverb', 'preposition', 'conjunction',
    'pronoun', 'determiner', 'exclamation', 'interjection', 'modal verb',
    'auxiliary verb', 'phrasal verb', 'prefix', 'suffix',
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


def strip_tags(s):
    s = re.sub(r'<sub>.*?</sub>', '', s, flags=re.S)
    s = re.sub(r'<sup>.*?</sup>', '', s, flags=re.S)
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s).replace('\xa0', ' ')
    s = re.sub(r'\s+([.,;:!?])', r'\1', s)
    return re.sub(r'\s+', ' ', s).strip()


def trim_clean(s, limit):
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(' ', 1)[0].rstrip(' ,;:-')
    return (cut + '…') if cut else s[:limit]


def extract_headword(raw):
    # First 500 chars before <br> or sound link usually hold ▪ I. abandon 1
    head_part = re.split(r'\bUK\b|\bUS\b|<font color="#21887d">|<br>', raw[:600], maxsplit=1)[0]
    txt = strip_tags(head_part)
    txt = re.sub(r'^[▪•\s]*[IVX]+\.\s*', '', txt).strip()
    txt = re.sub(r'\s+\d+$', '', txt).strip().lower()
    if re.fullmatch(r"[a-z][a-z'-]{1,40}", txt):
        return txt
    return ''


def parse_gir(raw):
    out = []
    for m in re.finditer(
        r'Get it right:.*?</font></i></font>(.*?)(?=<br>\s*(?:&nbsp;)*\s*<font color="#b904af"><b>\d+\.|<font color="#019444"><font>(?:Thesaurus|Derived|Phrasal|Word|Collocations)|<br>\s*<b><font color="#b904af">|$)',
        raw, re.S,
    ):
        blk = m.group(1)
        lines = [strip_tags(ln) for ln in re.split(r'<br\s*/?>', blk) if strip_tags(ln)]
        if not lines:
            continue
        rule = ''
        bad = ''
        ok = ''
        for ln in lines:
            if ln.startswith('✗') and not bad:
                bad = trim_clean(ln.lstrip('✗ ').strip(), 110)
            elif ln.startswith('✓') and not ok:
                ok = trim_clean(ln.lstrip('✓ ').strip(), 110)
            elif not rule and not ln.startswith(('✗', '✓')):
                rule = trim_clean(ln.rstrip(': ').strip(), 140)
        if bad or ok or rule:
            item = {}
            if rule:
                item['rule'] = rule
            if bad:
                item['bad'] = bad
            if ok:
                item['ok'] = ok
            out.append(item)
            if len(out) >= 2:
                break
    return out


def parse_collocations(raw):
    out = []
    seen_rel = set()
    for m in re.finditer(
        r'Collocations\s*</font></i></font>(.*?)(?=<font color="#019444"><font>(?:Thesaurus|Derived|Phrasal|Word|Get it right)|<font color="#b904af"><b>\d+\.|<br>\s*<b><font color="#b904af">|$)',
        raw, re.S,
    ):
        blk = m.group(1)
        lines = [ln for ln in re.split(r'<br\s*/?>', blk) if strip_tags(ln)]
        cur_rel = ''
        for ln in lines:
            plain = strip_tags(ln)
            if not plain:
                continue
            if plain.startswith('▪'):
                words = []
                for wm in re.finditer(r'<a href="entry://([^"]+)">([^<]+)</a>', ln):
                    w = strip_tags(wm.group(2)).lower()
                    if re.fullmatch(r"[a-z][a-z -]{0,30}", w) and w not in words:
                        words.append(w)
                if words and cur_rel and cur_rel not in seen_rel:
                    seen_rel.add(cur_rel)
                    out.append({'rel': cur_rel, 'w': words[:10]})
                    if len(out) >= 5:
                        return out
            else:
                cur_rel = re.sub(r'\s+', ' ', plain).strip()[:90]
    return out


def extract_macmillan(mdx_path):
    out = {}
    for raw in iter_mdx_records(mdx_path):
        if raw.startswith('@@@LINK='):
            continue
        hw = extract_headword(raw)
        if not hw:
            continue
        gir = parse_gir(raw) if 'Get it right:' in raw else []
        cols = parse_collocations(raw) if 'Collocations' in raw else []
        if not gir and not cols:
            continue

        pos_list = []
        for pm in re.finditer(r'<font color="#6020ae">([^<]+)</font>', raw[:1500]):
            pt = strip_tags(pm.group(1)).lower()
            if pt in POS_ALLOW and pt not in pos_list:
                pos_list.append(pt)

        cur = out.setdefault(hw, {})
        if pos_list:
            p0 = cur.setdefault('p', [])
            for p in pos_list:
                if p not in p0:
                    p0.append(p)
        if gir:
            g0 = cur.setdefault('g', [])
            for item in gir:
                if len(g0) < 2 and item not in g0:
                    g0.append(item)
        if cols:
            c0 = cur.setdefault('c', [])
            have_rel = {x['rel'] for x in c0}
            for item in cols:
                if len(c0) < 5 and item['rel'] not in have_rel:
                    c0.append(item)
                    have_rel.add(item['rel'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'macmillan.json'))
    args = ap.parse_args()

    data = extract_macmillan(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    sz = os.path.getsize(args.out)
    n_gir = sum(1 for v in data.values() if v.get('g'))
    n_col = sum(1 for v in data.values() if v.get('c'))
    print(f'Wrote {args.out}: words={len(data)}, with_gir={n_gir}, with_colloc={n_col}, size={sz} bytes ({sz / 1024 / 1024:.2f} MB)')
    for w in ('ability', 'accept', 'access', 'abandon', 'accent'):
        print(' ', w, '->', json.dumps(data.get(w), ensure_ascii=False))


if __name__ == '__main__':
    main()
