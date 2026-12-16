#!/usr/bin/env python3
"""Extract compact synonym discrimination groups & contrast cues from USE THE RIGHT WORD.mdx into utrw.json (local only).

Output schema (utrw.json):
  {
    "g": [ { "w": [...], "c": "...", "n": { "word": "..." }, "a": [...] }, ... ],
    "i": { "word": [gid, ...], ... }
  }
Stores only compact structural study cues (shared core theme, <=140-char per-word contrast note, antonyms),
stripping example sentences and long textbook prose.
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\USE THE RIGHT WORD.mdx'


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
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


def clean_cue(s, limit=210):
    # Remove bracketed example groups [...] and colon-introduced inline examples
    s = re.sub(r'\[[^\]]*\]', '', s)
    s = re.sub(r'\s*:\s*[^.;!?]+(?:[.;!?]|$)', '.', s)
    s = strip_tags(s)
    s = re.sub(r'\s+([.,;!?])', r'\1', s)
    # Fix mangled source em-dash ('digest ?in' or 'digest?in')
    s = re.sub(r'(?<=[a-z])\s*\?(?=[a-z])', ' — ', s)
    s = re.sub(r'\s{2,}', ' ', s).strip(' .;,:-')
    if not s:
        return ''
    # Keep first crisp clause/sentence
    m = re.match(r'^(.{18,}?[.!?]["”\']?)(?:\s|$)', s)
    if m and len(m.group(1)) <= limit:
        return m.group(1)
    if len(s) > limit:
        cut = s[:limit].rsplit(' ', 1)[0].rstrip(' ,;:-')
        return cut + '…' if cut else s[:limit]
    return s + ('' if s.endswith(('.', '!', '?')) else '.')


def extract_utrw(mdx_path):
    groups = []
    idx = {}
    seen_sig = set()

    for raw in iter_mdx_records(mdx_path):
        if raw.startswith('@@@LINK='):
            continue
        p_idx = raw.find('<P>')
        if p_idx < 0:
            continue
        hdr_html = raw[:p_idx]
        body_html = raw[p_idx:]

        words = []
        for m in re.finditer(r'<B><FONT color=blue>([^<]+)</FONT></B>', hdr_html, re.I):
            w = strip_tags(m.group(1)).lower()
            if re.fullmatch(r'[a-z][a-z -]{1,35}', w) and w not in words:
                words.append(w)
        if len(words) < 2:
            continue
        sig = tuple(words)
        if sig in seen_sig:
            continue
        seen_sig.add(sig)

        # Antonyms
        ants = []
        ant_m = re.search(r'<STRONG><FONT color=green>ANTONYMS</FONT></STRONG>\s*:?(.*?)(?:</P>|$)', body_html, re.I | re.S)
        if ant_m:
            for am in re.finditer(r'>([^<]+)</A>', ant_m.group(1), re.I):
                aw = strip_tags(am.group(1)).lower()
                if re.fullmatch(r'[a-z][a-z -]{1,35}', aw) and aw not in ants:
                    ants.append(aw)

        # Remove SEE / ANTONYMS footer paragraphs before parsing prose cues
        prose_html = re.sub(r'<P>\s*<STRONG><FONT color=green>(?:SEE|ANTONYMS).*?</P>', '', body_html, flags=re.I | re.S)
        # Strip bracketed examples and italic brown examples cleanly
        prose_clean = re.sub(r'\[[^\]]*\]', '', prose_html)
        prose_text = strip_tags(prose_clean)

        core = ''
        core_m = re.match(r'^((?:All of these|These|Both of these|Each of these)\b[^.]{10,240}\.)', prose_text, re.I)
        if core_m:
            core = clean_cue(core_m.group(1), 240)

        notes = {}
        # Find where each blue-highlighted group word appears in a contrast sentence
        # Normalize bold/blue markers to sentinel tags and keep paragraph boundaries spaced
        marked = re.sub(r'</?P\b[^>]*>', ' ', prose_clean, flags=re.I)
        marked = re.sub(r'<B><FONT color=blue>\s*([^<]+?)\s*</FONT></B>', r' @@W:\1@@ ', marked, flags=re.I)
        marked = strip_tags(marked)
        # Split on sentence boundaries (avoiding e.g. / i.e. / etc.)
        parts = re.split(r'(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<=[.!?])\s+(?=[A-Z"@])', marked)
        for s_idx, sent in enumerate(parts):
            if s_idx == 0 and core and re.match(r'^(?:All of these|These|Both of these|Each of these)\b', sent, re.I):
                continue
            wms = re.findall(r'@@W:([^@]+)@@', sent)
            if not wms:
                continue
            plain_sent = re.sub(r'@@W:([^@]+)@@', r'\1', sent)
            cue = clean_cue(plain_sent, 210)
            if not cue:
                continue
            for raw_w in wms[:2]:
                wl = raw_w.strip().lower()
                if wl in words and wl not in notes:
                    notes[wl] = cue

        gid = len(groups)
        obj = {'w': words}
        if core:
            obj['c'] = core
        if notes:
            obj['n'] = notes
        if ants:
            obj['a'] = ants[:8]
        groups.append(obj)
        for w in words:
            idx.setdefault(w, []).append(gid)

    return {'g': groups, 'i': idx}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'utrw.json'))
    args = ap.parse_args()

    data = extract_utrw(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    sz = os.path.getsize(args.out)
    print(f"Wrote {args.out}: groups={len(data['g'])}, words={len(data['i'])}, size={sz} bytes ({sz / 1024:.1f} KB)")
    for w in ('perspective', 'perception', 'absorb', 'abstain', 'obscure'):
        gids = data['i'].get(w) or []
        print(' ', w, '->', [data['g'][gid] for gid in gids[:1]])


if __name__ == '__main__':
    main()
