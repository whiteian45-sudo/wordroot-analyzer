#!/usr/bin/env python3
"""从本地《柯林斯COBUILD高阶英汉双解学习词典.mdx》提取轻量学习辅助数据（collins.json）。
仅提取星级词频（1~5 星）、细化语法词性与【搭配模式/语法信息】、整句式英汉核心释义与用法提示，
跳过已在 ex.json 收录的例句列表以大幅减小体积。生成的 collins.json 列入 .gitignore，仅限本机使用。
"""
import argparse
import html
import json
import os
import re
import struct
import zlib

DEFAULT_MDX = r'E:\Program Files (x86)\GoldenDict-Windows\content\柯林斯COBUILD高阶英汉双解学习词典.mdx'
DIR = os.path.dirname(os.path.abspath(__file__))

HEAD_RE = re.compile(r'^\s*<font[^>]*font-weight:\s*bold[^>]*>([^<]+)</font>(?:\s*<font[^>]*>\s*([●○]{5})\s*</font>)?', re.I)
SENSE_RE = re.compile(
    r'<div style=[\'"]display:block;background-color:#f5f7fc;[\'"]>(.*?)</div>\s*(?:<ol|</div>)',
    re.S | re.I
)
POS_TAG_RE = re.compile(r'<span[^>]*tid=[\'"][^"\']+[\'"][^>]*>([^<]+)</span>', re.S | re.I)
ZH_RE = re.compile(r'<span style=[\'"]color:#0077cf[\'"]>\s*([^<]+)</span>', re.S | re.I)
GRAM_RE = re.compile(r'【(?:语法信息|搭配模式)】：([^<\n]+(?:<[^>]+>[^<\n]+)*)', re.I)
TIP_RE = re.compile(r'<div class=[\'"]en_tip[\'"]>(.*?)</div>', re.S | re.I)
TAG_RE = re.compile(r'<[^>]+>')


def clean_txt(s):
    s = TAG_RE.sub('', s)
    s = re.sub(r'<[^>]*$', '', s)
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()


def clean_pos(raw_pos):
    # "ADJ-GRADED\t能被表示程度的副词..." -> compact readable tag
    parts = [p.strip() for p in re.split(r'\t+', html.unescape(raw_pos)) if p.strip()]
    if not parts:
        return ''
    code = parts[0]
    zh = parts[1] if len(parts) > 1 else ''
    # Compact verbose Chinese grammar descriptions
    zh_short_map = {
        '能被表示程度的副词或介词词组修饰的形容词': '可分级形容词',
        '不能被表示程度的副词修饰的形容词': '不可分级形容词',
    }
    zh = zh_short_map.get(zh, zh)
    if len(zh) > 16:
        zh = zh[:16]
    return f'{code} · {zh}' if zh else code


def parse_entry(raw_html):
    m = HEAD_RE.match(raw_html)
    if not m:
        return None, None
    hw = html.unescape(m.group(1)).strip().lower()
    if not re.fullmatch(r'[a-z]{2,30}', hw):
        return None, None
    stars_str = m.group(2) or ''
    freq = stars_str.count('●')

    # Extract en_tip notes (concise grammar/usage tips)
    tips = []
    for tm in TIP_RE.finditer(raw_html):
        gm = re.search(r'<font[^>]*color=gray[^>]*>(.*?)</font>', tm.group(1), re.S | re.I)
        if gm:
            t_zh = clean_txt(gm.group(1)).lstrip('• ').strip()
        else:
            t_zh = clean_txt(tm.group(1)).lstrip('• ').strip()
        # Separate glued EN+ZH sentence if needed
        t_zh = re.sub(r'([a-zA-Z.!?])([\u4e00-\u9fff])', r'\1 \2', t_zh)
        if t_zh and len(t_zh) <= 140 and t_zh not in tips:
            tips.append(t_zh)
            if len(tips) >= 2:
                break

    # Extract core senses (splitting on <div class="collins_en_cn"> gives clean header boxes)
    senses = []
    gram_all = []
    for block in raw_html.split('<div class="collins_en_cn">')[1:]:
        hm = re.match(r'\s*<div style=[\'"]display:block;background-color:#f5f7fc;[\'"]>(.*?)(?:<ol\b|<li\b|$)', block, re.S | re.I)
        if not hm:
            continue
        hdr = hm.group(1)
        gram_idx = hdr.find('id="word_gram_')
        if gram_idx < 0:
            gram_idx = hdr.find("id='word_gram_")
        hdr_main = hdr[:gram_idx] if gram_idx >= 0 else hdr
        hdr_gram = hdr[gram_idx:] if gram_idx >= 0 else ''

        pm = POS_TAG_RE.search(hdr_main)
        pos_str = clean_pos(pm.group(1)) if pm else ''
        if pos_str.startswith('PHRASE') or pos_str.startswith('PHRASAL'):
            continue
        zm = ZH_RE.search(hdr_main)
        zh_str = clean_txt(zm.group(1)) if zm else ''

        # Natural English definition comes after zh_str's </span>
        en_def = ''
        if zm:
            after_zh = hdr_main[zm.end():]
            after_zh = re.split(r'<span\s*>\s*<div\b|<div\b', after_zh, maxsplit=1, flags=re.I)[0]
            en_def = clean_txt(after_zh)
            en_def = re.sub(r'\s*【.*?】.*$', '', en_def).strip()

        for gmatch in GRAM_RE.finditer(hdr_gram or hdr):
            pat = clean_txt(gmatch.group(1).split('</div>')[0])
            if pat and len(pat) <= 36 and pat not in gram_all:
                gram_all.append(pat)

        if pos_str or zh_str or en_def:
            if len(senses) < 4:
                senses.append([pos_str, zh_str, en_def])

    if not freq and not senses and not gram_all and not tips:
        return hw, None

    obj = {}
    if freq:
        obj['f'] = freq
    if gram_all:
        obj['g'] = gram_all[:6]
    if senses:
        obj['s'] = senses
    if tips:
        obj['t'] = tips
    return hw, obj


def extract_collins(mdx_path):
    words = {}
    with open(mdx_path, 'rb') as f:
        hl = struct.unpack('>I', f.read(4))[0]
        f.read(hl + 4)
        _, _, _, kb_ic, kb_sz = struct.unpack('>QQQQQ', f.read(40))
        f.read(4 + kb_ic + kb_sz)
        nrb, _, risz, _ = struct.unpack('>QQQQ', f.read(32))
        ri = f.read(risz)
        rbs = [struct.unpack('>QQ', ri[i*16:(i+1)*16]) for i in range(nrb)]

        buf = b''
        for cs, _ in rbs:
            rc = f.read(cs)
            dec = zlib.decompress(rc[8:]) if rc[:4] == b'\x02\x00\x00\x00' else rc
            buf += dec
            while b'\x00' in buf:
                rec, buf = buf.split(b'\x00', 1)
                raw = rec.decode('utf-8', errors='replace')
                if raw.startswith('@@@LINK='):
                    continue
                hw, obj = parse_entry(raw)
                if not hw or not obj:
                    continue
                if hw not in words:
                    words[hw] = obj
                else:
                    cur = words[hw]
                    if obj.get('f', 0) > cur.get('f', 0):
                        cur['f'] = obj['f']
                    for pat in obj.get('g', []):
                        if pat not in cur.setdefault('g', []) and len(cur['g']) < 6:
                            cur['g'].append(pat)
                    if not cur.get('s') and obj.get('s'):
                        cur['s'] = obj['s']
                    elif obj.get('s') and len(cur.get('s', [])) < 4:
                        seen_zh = {x[1] for x in cur['s']}
                        for s_item in obj['s']:
                            if s_item[1] not in seen_zh and len(cur['s']) < 4:
                                cur['s'].append(s_item)
                                seen_zh.add(s_item[1])
                    if obj.get('t'):
                        for tp in obj['t']:
                            if tp not in cur.setdefault('t', []) and len(cur['t']) < 2:
                                cur['t'].append(tp)
    return words


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mdx', default=DEFAULT_MDX)
    ap.add_argument('--out', default=os.path.join(DIR, 'collins.json'))
    args = ap.parse_args()

    words = extract_collins(args.mdx)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(words, f, ensure_ascii=False, separators=(',', ':'))
    sz = os.path.getsize(args.out)
    starred = sum(1 for v in words.values() if v.get('f'))
    with_gram = sum(1 for v in words.values() if v.get('g'))
    print(f'Wrote {args.out}: words={len(words)}, starred={starred}, with_gram={with_gram}, size={sz} bytes ({sz/1024/1024:.2f} MB)')
    for w in ['create', 'write', 'happy', 'go', 'consider', 'bold', 'afresh', 'child']:
        print(' ', w, '->', json.dumps(words.get(w), ensure_ascii=False))


if __name__ == '__main__':
    main()
