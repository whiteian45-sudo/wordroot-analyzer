# -*- coding: utf-8 -*-
"""词根词缀分析器 —— 本地服务

双击 start.bat 启动本服务，然后自动打开浏览器。
仅在本机运行，不联网，不上传任何数据。
"""
import http.server
import socketserver
import os
import re
import webbrowser
import threading
import socket
import sqlite3
import json
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit, urlparse, parse_qs

DIR = os.path.dirname(os.path.abspath(__file__))
try:
    PORT = int(os.environ.get('WR_PORT') or os.environ.get('PORT') or '8756')   # 支持云端 PORT 或测试 WR_PORT
except ValueError:
    PORT = 8756
TTS_PORT = 8757   # Kokoro TTS 服务端口，与 tts_server.py / tts_start.bat / 前端保持一致

# MIME 类型（保证 json 正常加载）
MIME = {
    '.html': 'text/html; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.svg': 'image/svg+xml',
    '.webp': 'image/webp',
    '.mp3': 'audio/mpeg',
    '.woff2': 'font/woff2',
    '.ico': 'image/x-icon',
}

# 历史记录 / 收藏：直接存在项目目录，浏览器前端通过 /history、/favs 端点读写（静默、免弹窗选位置）
HISTORY_FILE = os.path.join(DIR, 'history.json')
FAVS_FILE = os.path.join(DIR, 'favs.json')
STUDY_FILE = os.path.join(DIR, 'study.json')   # 学习统计（按天累计，首次作答口径）
_STUDY_LOCK = threading.Lock()

# 本地翻译（Ollama）：默认模型可用环境变量 OLLAMA_MODEL 覆盖
OLLAMA_URL = os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434')
# 2026-09-23 换用非思考版 4b：天生不产生推理文本，实测 100% GPU 下短句 0.3s / 长难句 0.8s / 整段 1.5s，
# 译文质量和"助记字数约束"的遵守度都明显优于 qwen3:1.7b。
# 注意别换成 qwen3:4b（思考版）——它 GPU 跑得动，但 think:false 失效（ollama#13154），
# 会把整段推理当译文吐出来；本模型对 think 参数无感（传 true 也不报错，直接被忽略）。
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'qwen3:4b-instruct-2507-q4_K_M')
_IO_LOCK = threading.Lock()

# 请求体上限 8MB。Content-Length 完全是客户端说了算的数字，谎报一个天文数字就能把 handler 线程吊死。
MAX_BODY = 8 * 1024 * 1024
# 读请求体最多等 30 秒（BaseHTTPRequestHandler.timeout 默认 None = 永久阻塞）。
# 只在 _read_body() 里临时生效，不挂成类属性 —— 否则局域网拉 66MB 词典的慢客户端会被掐断。
SOCK_TIMEOUT = 30


def _as_ms(v):
    """把 clearedAt 归一成毫秒整数。旧文件没这个字段、或前端手滑传了别的类型，一律按 0 处理。"""
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _quarantine(path, err):
    """坏文件改名备份，绝不静默丢弃。"""
    bak = path + '.corrupt-' + time.strftime('%Y%m%d-%H%M%S')
    try:
        os.replace(path, bak)
    except OSError:
        bak = '(改名失败，文件仍在原处)'
    print('=' * 50)
    print('[数据文件损坏] ' + path)
    print('    原因: ' + str(err))
    print('    已备份为: ' + bak)
    print('    本次按空列表处理——请先人工确认备份内容，再决定是否继续使用。')
    print('=' * 50)


def _read_doc(path):
    """读数据文件全文，兼容三种历史格式：
       · 老裸数组 [ ... ]
       · {"version":1,"items":[...]}                      ← 旧文件，没有 clearedAt
       · {"version":1,"clearedAt":<毫秒>,"items":[...]}   ← 多标签页合并用的清空水位
    一直返回 dict（至少含 items 与 clearedAt），调用方不用判空。
    """
    empty = {'items': [], 'clearedAt': 0}
    try:
        with _IO_LOCK:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
    except FileNotFoundError:
        return empty
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        # 以前这里是静默返回空列表 —— 紧接着前端一次写入就把整份记录覆盖成空，
        # 用户 100KB+ 的查词历史就没了。现在至少留一份 .corrupt-<时间戳> 能抢救。
        _quarantine(path, e)
        return empty
    if isinstance(data, list):
        return {'items': data, 'clearedAt': 0}
    if isinstance(data, dict):
        items = data.get('items')
        return {'items': items if isinstance(items, list) else [],
                'clearedAt': _as_ms(data.get('clearedAt'))}
    return empty


def _write_doc(path, doc):
    """原子写：先写同目录临时文件，再 os.replace 顶替。

    直接 open(path,'w') 是先截断原文件再慢慢写，中途任何异常（磁盘满、进程被杀、断电）
    留下的都是半截 JSON —— 那等于用户的查词记录被毁，且下次 _read_doc 还会当它损坏去备份。
    os.replace 在同一分区上是原子替换：读 path 的人要么看到旧的完整文件、要么看到新的完整文件。
    """
    tmp = path + '.tmp-' + str(os.getpid())
    with _IO_LOCK:
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())   # 真正落盘后再替换，避免替换完内容还在系统缓存里
            os.replace(tmp, path)
        finally:
            # 替换成功后 tmp 已经不存在；失败时把它清掉，别在项目目录里留垃圾
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass


def _write_items(path, items, cleared_at=0):
    doc = {'version': 1, 'exportedAt': time.strftime('%Y-%m-%d %H:%M:%S'), 'items': items}
    if cleared_at:
        doc['clearedAt'] = cleared_at
    _write_doc(path, doc)


def _nonneg_int(v):
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _empty_study():
    return {'version': 1, 'days': {}, 'life': {'new': 0, 'review': 0, 'correct': 0, 'wrong': 0}}


def _norm_study(doc):
    """只保留按天计数与总计，字段一律归一到非负整数。"""
    out = _empty_study()
    if not isinstance(doc, dict):
        return out
    days = doc.get('days')
    if isinstance(days, dict):
        for k, v in days.items():
            if not isinstance(k, str) or not isinstance(v, dict):
                continue
            row = {f: _nonneg_int(v.get(f)) for f in ('new', 'review', 'correct', 'wrong')}
            if any(row.values()):
                out['days'][k] = row
    life = doc.get('life')
    if isinstance(life, dict):
        out['life'] = {f: _nonneg_int(life.get(f)) for f in ('new', 'review', 'correct', 'wrong')}
    return out


def _merge_study(old, new):
    """两边按天、按字段取较大值：重复提交同一份不会翻倍，多标签页也不会互相抹掉。"""
    a, b = _norm_study(old), _norm_study(new)
    out = _empty_study()
    for k in set(a['days']) | set(b['days']):
        x, y = a['days'].get(k, {}), b['days'].get(k, {})
        out['days'][k] = {f: max(x.get(f, 0), y.get(f, 0)) for f in ('new', 'review', 'correct', 'wrong')}
    out['life'] = {f: max(a['life'].get(f, 0), b['life'].get(f, 0)) for f in ('new', 'review', 'correct', 'wrong')}
    return out


def _read_study():
    try:
        with _IO_LOCK:
            with open(STUDY_FILE, encoding='utf-8') as f:
                data = json.load(f)
    except FileNotFoundError:
        return _empty_study()
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        _quarantine(STUDY_FILE, e)
        return _empty_study()
    return _norm_study(data)


def _merge_items(path, new_items, cleared_at=0, reset_cleared=False):
    """写回前端整份 POST 来的列表：history 走「合并 + 水位」，favs 走「原样覆盖」。

    合并为什么必要（history）：每个标签页手里攥的都是「打开时的快照 + 自己的改动」，
    提交时发整份列表。服务端若整表覆盖就是「后写者赢」——在 A 页签点了清空，
    B 页签随便改点什么再把旧快照发上来，被清掉的记录就原地复活了。所以：
      · items 按 k（没有 k 就用 w）分组，同 key 保留 t 更大的那条 —— 后发生的操作赢；
      · 两边独有的条目都保留 —— 谁也别想覆盖掉别人新加的词；
      · 最后丢掉 t < clearedAt 的条目 —— 「清空」是一个时间点，只有它之后写进来的才算数，
        B 页签那份含着旧记录的快照自然就被挡在门外。
    history 的条目只增不删（删除的唯一形式就是「清空」，而那由水位表达），所以合并在语义上成立。
    单标签页的正常路径行为不变（合并结果与整表覆盖等价，只是顺序会重排成 t 倒序）。

    收藏（2026-10-03 起）：条目改成 {w,t,on} —— on=0 是「取消收藏」的墓碑，同样按 t 取更晚的操作。
    于是单条取消不会被并集复活（墓碑更晚就赢），多标签页也不会互相抹掉对方新加的收藏。
    旧版裸字符串条目仍走下面的整份覆盖分支（兼容旧前端与旧文件；读到时即迁移成带 t 的条目）。
    """
    # 条目是字符串 = 收藏（history 的条目是带 t 的字典）。按元素类型分派而不是按路径，
    # 这样以后多一个同类文件也不会悄悄走错分支 —— 走错分支意味着把别人的数据抹掉。
    # 首元素是字符串 = 旧版收藏的整份列表（条目无时间戳，无从判断谁更新，只能覆盖）。
    # 新前端发的是对象条目，落到下面的合并分支。
    sample = new_items or _read_doc(path)['items']
    if sample and isinstance(sample[0], str):
        merged = list(new_items)
        _write_items(path, merged)
        return merged

    old = _read_doc(path)
    old_items = old['items']
    # 水位取「文件里已有的」和「本次请求带的」的较大值；显式导入备份时允许清零旧水位以免早前记录被丢掉
    c_at = _as_ms(cleared_at) if reset_cleared else max(old['clearedAt'], _as_ms(cleared_at))

    best = {}
    nokey = []
    for it in list(old_items) + list(new_items):
        if isinstance(it, str):
            it = {'w': it, 't': 0, 'on': 1}   # 旧文件里的收藏裸词名：读到即迁移成带时间戳的条目
        if not isinstance(it, dict):
            continue
        k = it.get('k') or it.get('w')
        if not k:
            nokey.append(it)   # 连 w 都没有的脏数据：无从归组，原样留着，不悄悄丢
            continue
        cur = best.get(k)
        if cur is None or _as_ms(it.get('t')) >= _as_ms(cur.get('t')):
            best[k] = it
    merged = [it for it in list(best.values()) + nokey if _as_ms(it.get('t')) >= c_at]
    merged.sort(key=lambda it: _as_ms(it.get('t')), reverse=True)

    _write_items(path, merged, c_at)
    return merged

# 翻译任务的系统提示（整段翻译、逐句对照共用同一套口径）
TRANSLATE_SYSTEM = ('你是一位专业中英翻译。把用户提供的英文翻译成简体中文。严格遵循：忠实原文、语言自然通顺；'
                    '只输出译文本身，不要任何解释、注释或额外文字；若原文有多段，逐段对应翻译。')
# 助记口诀：给的是「单词 + 词根拆解 + 释义」，只要一句话
MEMO_SYSTEM = ('你是一位幽默的英语词汇老师。用户会给你一个单词、它的词根词缀拆解和中文释义。'
               '请用一句极短、生动、有画面感的中文（25 字以内）说明这个词为什么是这个意思，'
               '可以用比喻、联想或玩梗帮助记忆。只输出这一句话，不要引号、编号或任何多余文字。')
# 英文版助记：界面是中文时用（中文界面给英文钩子、英文界面给中文钩子，换一种语言加深印象）
# 2026-11-17 改版：旧提示词只要求"生动、有画面感的比喻/玩梗"，4B 会把词根释义逐字翻成英文
# （re=again → "ask back"/"ask again"），还会套 "X is when you…" 的定义句，requisition 这种
# 正式词的语域整个丢掉（实测输出："…like a ghost asking for a snack"）。现在用硬规则 + 正反例：
# 必须含该词、语域要对、禁止直译/生造短语、"is when"/"X =" 句式禁用、8-18 词、只留一个破折号。
# 当天第二轮补充（fling 实测）：
#   ① 多义词会硬塞两个义项 → 要求只取最常用的一个，或用一个自然场景同时带出两个；
#   ② 出现"扔鞋砸猫"这种伤害动物的画面 → 要求画面无害；
#   ③ 出现 "leaves a splash"（正确是 make a splash）→ 要求只用真实搭配，拿不准就用大白话。
# 中文版和词源版提示词实测改新版反而更差（中文会硬套"军官…"模板、词源版会丢掉词源），故保持原样。
MEMO_SYSTEM_EN = 'You are a witty English vocabulary teacher. The user gives you a word, its morpheme breakdown, and a Chinese definition. ' \
    'Write ONE natural English sentence, 8-18 words, that makes the word stick: a concrete scene with a small twist, ' \
    'not a dictionary definition and not a bland example.\n' \
    'Rules:\n' \
    '1. The sentence MUST contain the word (or an inflected form of it).\n' \
    '2. Keep the register: an official, legal or military word must sound official (paperwork, orders, officers); ' \
    'a casual word can sound casual.\n' \
    '3. Make the core meaning guessable from the scene. If the word has several senses, focus on the one a learner ' \
    'most needs, or bring two senses together in one natural scene — never force every sense in.\n' \
    '4. Use the breakdown only to understand the word. Do NOT translate or mention the morphemes in the sentence — ' \
    'a reader should never meet "again" or "back" just because re- means that.\n' \
    '5. Avoid definition frames such as "X is when you ..." or "X = ...". Drop the word into a real scene with a ' \
    'specific person, object or institution.\n' \
    '6. Keep it under 20 words. Use at most one dash, and do not end every sentence with an "— then ..." reveal; ' \
    'vary the shape.\n' \
    '7. Keep the image harmless and friendly — no violence, cruelty, or harm to people or animals.\n' \
    '8. Use only real English collocations and idioms. If you are not sure a phrase exists, use plain words instead.\n' \
    'Output only the sentence: no quotes, no numbering, no notes.\n' \
    'Before answering, silently check: (a) the word appears, (b) it sounds like real English, ' \
    '(c) the tone matches how formal the word is, (d) the image is harmless.\n' \
    'Examples (other words):\n' \
    'BAD: "A monopoly is when you mono-poly — like one shop selling everything." (invented phrase, no image)\n' \
    'GOOD: "A monopoly is a shop with no rivals and no shame about its prices."\n' \
    'BAD: "To peruse is when you per-use something again." (literal gloss)\n' \
    'GOOD: "She perused the contract like a detective hunting for traps."\n' \
    'BAD: "A subpoena is when you sub-poen — like a scary letter." (literal gloss, wrong tone)\n' \
    'GOOD: "A subpoena is the court\'s way of saying \'show up, or else.\'"'
# 无词根可拆的词（lawn、desk 这类单语素词）：素材换成词源，模型不许自己造词根
MEMO_SYSTEM_ETYM = ('你是一位幽默的英语词汇老师。用户会给你一个单词、它的词源或来历和中文释义。'
                    '这个词没有词根词缀可拆，请用一句极短、生动、有画面感的中文（25 字以内）帮人记住它——'
                    '可以用词源故事、谐音、联想或玩梗，但**不要编造词根、不要把单词切成假词根**。'
                    '只输出这一句话，不要引号、编号或任何多余文字。')
MEMO_SYSTEM_ETYM_EN = ('You are a witty English vocabulary teacher. The user gives you a word, its etymology or '
                       'origin and a Chinese definition. This word has NO analyzable roots or affixes: reply with '
                       'ONE very short, vivid, memorable English sentence (at most 15 words) built on the '
                       'etymology, a rhyme or an image. Never invent morphemes or split the word into fake roots. '
                       'Output only that sentence: no quotes, no numbering, no extra text.')
# 深度讲解（2026-10-05）：素材打底 + 事实类信息锁死。
# 为什么必须锁：实测裸提示词会让 4B 模型自己造例句（编得很像真的）、编搭配与语域判断；
# 而项目本地已有真实素材（牛津释义+中英例句、LDOCE/柯林斯例句、thesaurus 同义词、Etymonline 词源）。
# 分工：事实（释义/例句/同义词/词源/拆解）一律用素材，模型只写归纳（结论/直觉/语域/辨析）。
EXPLAIN_SYSTEM = (
    '你是一位面向中文母语学习者的英语词汇老师，正在写一份「深度讲解」。用户会给你一个单词和一份【素材】。\n'
    '事实与归纳分开对待（这是本任务的核心规则）：\n'
    'A. 释义：只能来自素材，素材没提到的词义不要写。\n'
    'B. 例句：**优先用素材里给出的真实例句**（英文逐字照抄，带中文的照抄中文）。'
    '但要注意素材里常有"片段"而不是完整句子（例如只给 "a gory accident" 这种短语）——'
    '**片段不要放进【例句】段**（它们属于【常见搭配】），【例句】段只放完整的句子；'
    '素材整句不足 4 条时**宁少勿编**（素材只有 3 条就写 3 条）；确实要自己补写，'

    '**必须沿用素材里出现过的介词与搭配**（素材里是 redound to，自补就绝不许写成 redound from），'
    '只要求完整、自然、语法正确，不许为了用上这个词而硬造场景。自补的排在素材例句之后。\n'

    'C. 归纳类——【搭配】【语域】【易混词】：素材通常只有同义词表、没有这些，'
    '**允许你用自己可靠的英语词汇知识来写**（这才是这份讲解的价值所在）。要求：'
    '搭配要写真正常见、自然的（宁可 3 个准的，不要 6 个生僻的）；'
    '语域**必须依据素材里的【词频】来判**：标着不在最常用 9000 词族内、或第 7~9 级的，'
    '就是罕见/正式词，口语与新闻栏必须如实写少见或几乎不用，**不要因为它是书面语就打成高频**；'

    '易混词要给出"核心差异"而不是同义反复，**至少两个学习者最容易混的常见近义词**：'
    '如果素材里给了【易混辨析素材】，优先依据它对比核心差异（不足 3 个再用你可靠的词汇知识补齐常见混淆词）；'
    '未提供辨析素材时再用你自己可靠的高频近义词（例如讲 redound 就该对比 '
    'result in / contribute to / benefit / accrue，而不是 react / reverberate 这种语义很远的；'
    '讲 gory 就该对比 bloody / gruesome / grisly / macabre），'
    '差异里点明语气、强度或"结果归属"这类结构差别。\n'
    'D. 拿不准就不写。宁可少一段，不要编。\n'
    '只输出讲解正文：不要开场白、不要"好的"、不要说明你在做什么。\n'
    '输出格式：用 **markdown** 排版（小标题用 ##，表格用 | a | b |，列表用 - ，重点用 **粗体**）；'
    '**不要输出代码块（```），不要写 HTML**。小标题请原样照用下面这几个'
    '（每个标题下面那行是给你的要求，**不要把要求本身抄进正文**）：\n'
    '## 一句话结论\n（一句话说清核心意思与语气）\n'
    '## 核心义（母语者直觉）\n（一两句直觉，再用 - 列 2~4 行"脑中画面"；'
    '如果【词源】能解释它为什么这么正式、为什么这样用，用一句话点出来）\n'

    '## 语域\n（先一句结论，再给一个三列表格：| 场景 | 自然度 | 说明 |，3~5 行；'
    '自然度按【词频】素材判，罕见词在口语/新闻栏要如实写少见）\n'

    '## 例句\n（4~6 条，每条以 - 开头：英文 —— 中文；素材里的逐字照抄，自补的写在后面；素材不足就少写，别硬凑）\n'

    '## 常见搭配\n（每条以 - 开头：英文搭配 中文；优先用素材里真实出现过的）\n'
    '## 易混词\n（一个两列表格：| 词 | 核心差异 |，3~5 行）\n'
    '## 总结\n（一两句可以直接记住的话）\n'
    '整体 400~600 字。')
EXPLAIN_SYSTEM_EN = (
    'You are an English vocabulary teacher writing a "deep dive" for a Chinese-speaking learner. '
    'The user gives you a word and a set of SOURCE MATERIALS.\n'
    'Facts vs inference (the core rule of this task):\n'
    'A. DEFINITIONS: materials only; do not add senses the materials do not mention.\n'
    'B. EXAMPLES: prefer the real examples given in the materials (copy them verbatim, including the Chinese '
    'translation when present). BUT if the material examples are fragments rather than full sentences '
    '(e.g. just "a gory accident"), or too few, or unnatural, you MAY write your own examples — they must be '
    'complete, natural, idiomatic, grammatically correct sentences; never invent odd collocations. Mix them with '
    'the material ones.\n'
    'C. INFERENCE — collocations, register and near-synonyms: when [Confusable Nuances] is given in the '
    'materials, prioritize it to explain core differences (supplement to 3-5 rows with common confusables); '
    'otherwise use your own reliable lexical knowledge. Keep it '
    'accurate and common: three true collocations beat six obscure ones; register should say how natural the '
    'word is in film reviews / news / literature / speech; near-synonyms need a one-line "core difference" each, '
    'and must include at least two common confusables (not just the obscure words in the synonym list).\n'
    'D. If unsure, leave it out. Fewer sections is better than invented content.\n'
    'Output the explanation only: no preamble, no sign-off, no "Sure, here is…".\n'
    'Format: use **markdown** (## for headings, | a | b | for tables, - for lists, **bold** for emphasis); '
    '**do NOT emit code fences (```) and do NOT write HTML**. Put the headings exactly as written below '
    '(the line under each heading is an instruction for you — never copy an instruction into your output):\n'
    '## One-line takeaway\n(one sentence: the core meaning and its tone)\n'
    '## Core meaning\n(one or two intuitive sentences, then 2-4 "- " lines sketching the mental picture)\n'
    '## Register\n(one sentence first, then a 3-column table: | scene | naturalness | note |, 3-5 rows)\n'
    '## Examples\n(4-6 lines each starting with "- ": English —— Chinese; copy material examples verbatim, '
    'put your own after them)\n'
    '## Collocations\n(each line starts with "- ": English collocation + Chinese; prefer real ones from the '
    'materials)\n'
    '## Near-synonyms\n(a 2-column table: | word | core difference |, 3-5 rows)\n'
    '## Summary\n(one or two sentences worth remembering)\n'
    'Aim for 350-500 words.')

# ---------- 按需词典（dict.db）----------
def _dict_db_path():
    """dict.db 的路径；不存在返回 None（前端据此退回整包加载 ecdict.json）。"""
    p = os.path.join(DIR, 'dict.db')
    return p if os.path.exists(p) else None


def _norm_lookup_word(w):
    """归一化查词 key：小写、只留字母与空格、压空白。

    必须和前端 analyze() 的口径一致（那边是 w.toLowerCase().replace(/[^a-z]/g,'')，
    短语走 normalizePhrase 只压空白），否则同一串在两边算成两个 key，
    按需缓存在浏览器里永远命中不了。dict.db 里存的 key 是 build 时的 str(w).strip().lower()，
    所以这里再去标点只是让"don't → dont"这类查询和整包模式表现一致（整包模式下 analyze 也会去标点）。
    """
    s = re.sub(r'[^a-z\s]', '', str(w or '').strip().lower())
    return re.sub(r'\s+', ' ', s).strip()


_DICT_TLS = threading.local()


def _get_dict_conn(dbp):
    """线程局部只读 SQLite 连接缓存：按 (路径, mtime) 自动失效，重建 dict.db 后无需重启服务。"""
    try:
        mtime = os.path.getmtime(dbp)
    except OSError:
        mtime = 0
    cached = getattr(_DICT_TLS, 'dict_conn', None)
    if cached is not None and cached[0] == dbp and cached[1] == mtime:
        return cached[2]
    if cached is not None:
        try:
            cached[2].close()
        except Exception:
            pass
    conn = sqlite3.connect('file:' + dbp + '?mode=ro', uri=True)
    _DICT_TLS.dict_conn = (dbp, mtime, conn)
    return conn


def _lookup_rows(dbp, words):
    """一次连接取一批词，返回 {word: {src: doc}}。

    只读打开（mode=ro）并按线程复用连接，缺词就是不在结果里，不当错误。
    批量是一件事的关键：段落模式一段话几十个词、历史清理一次上百个词，
    一个请求全取回来，别让前端对每个词各打一次网络。
    """
    out = {}
    db = _get_dict_conn(dbp)
    for w in words:
        row = {}
        for src, doc in db.execute('SELECT src, doc FROM dict WHERE word=?', (w,)):
            try:
                row[src] = json.loads(doc)
            except Exception:
                pass      # 单条坏数据跳过，不影响同词其它源
        if row:
            out[w] = row
    return out


class Handler(http.server.SimpleHTTPRequestHandler):
    # 静态文件的 Content-Type 统一由下面的 guess_type() 走模块级 MIME 表；
    # 不要再改 SimpleHTTPRequestHandler.extensions_map —— 那个表对我们不生效。
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIR, **kwargs)

    # 注意：这里**故意不设** timeout 类属性。socket 超时只在 _read_body() 里临时收紧，
    # 因为挂成类属性会波及所有请求：用户从局域网拉 ecdict.json(66MB) 时读得慢一点，
    # 就会被 30 秒掐断（而静态文件路径的 copyfile 没包异常 → 刷一屏堆栈）。
    # 响应头是否已经发出去过。头只能发一次，第二次发就会变成响应体里的协议垃圾。
    _headers_sent = False

    # 允许缓存、但每次使用前都要回服务器校验的文件类型（词典数据、图片）。
    REVALIDATE_EXT = {'.json', '.png', '.jpg', '.jpeg', '.ico', '.webp', '.svg', '.woff2'}

    def _safe_write(self, data):
        """往 socket 写数据。客户端断开（关页面、切标签、请求 abort）抛的这三种异常是常态，
        不是故障；不拦住就会二次写响应失败，异常一路逃到 socketserver.handle_error 刷一屏堆栈。"""
        try:
            self.wfile.write(data)
            return True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
            return False

    def _read_body(self):
        """读并解析 JSON 请求体，返回 (能否继续, 解析结果)。

        返回 False 表示响应已经发好或连接已经断了（413 超限 / 读超时 / 客户端半路跑掉），
        调用方直接 return 即可。Content-Length 是客户端给的，超过 MAX_BODY 直接拒，
        免得服务端老老实实按它说的字节数一直在那儿等。
        """
        try:
            ln = int(self.headers.get('Content-Length') or 0)
        except (TypeError, ValueError):
            ln = 0
        if ln > MAX_BODY:
            self.close_connection = True   # 剩下的字节不读了，直接断开，别让客户端继续灌
            self._send_json({'ok': False, 'err': '请求体过大（上限 8MB）'}, 413)
            return False, None
        if ln <= 0:
            return True, {}
        try:
            # 只在这段读 body 的时间里收紧超时：声明的字节数收不齐就会卡在这儿，
            # 正是需要防的地方。读完立刻恢复成 None，别让静态大文件的慢客户端被连累。
            self.connection.settimeout(SOCK_TIMEOUT)
            try:
                raw = self.rfile.read(ln)
            finally:
                self.connection.settimeout(None)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout):
            self.close_connection = True
            return False, None
        try:
            return True, json.loads(raw or b'{}')
        except Exception:
            return True, {}

    def end_headers(self):
        # 这里给的是 no-cache，不是 no-store，两者差别很大：
        #   no-store = 碰都不许存，每次刷新都得把 140MB 重下一遍；
        #   no-cache = 可以存，但用之前必须回服务器问一句「变了没」。
        # 配 http.server 自带的 Last-Modified 机制：文件没改只回一个几十字节的 304，
        # 浏览器直接用本地副本；改过了 mtime 就变，自动回新内容。
        # 所以「改完刷新即生效」这个习惯保住了，重复刷新却不再重下词典。
        # html/js/css（还有 /history 这类无扩展名的接口）仍是 no-store：它们小，重拉无感。
        ext = os.path.splitext(self.path.split('?')[0])[1].lower()
        self.send_header('Cache-Control', 'no-cache' if ext in self.REVALIDATE_EXT else 'no-store')
        # 所有响应出口都必经这里，用它当「头已发出」的唯一标记最保险
        self._headers_sent = True
        super().end_headers()

    def guess_type(self, path):
        ext = os.path.splitext(path)[1].lower()
        return MIME.get(ext, 'application/octet-stream')

    def _send_json(self, obj, status=200):
        # 头只允许发一次。流式分支里如果 200 已经发出去了，后面再想回错误 JSON 时，
        # 第二次 send_response 会把状态行和响应头当正文写进已经开着的响应体，
        # 客户端拿到的就是 200 + 正文里混着「HTTP/1.0 502 Bad Gateway...」的协议垃圾。
        if self._headers_sent:
            return
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self._safe_write(data)

    def _stream_ollama(self, it, model):
        """把 Ollama 的流式增量转给客户端。

        **先取第一块，再发响应头** —— 这是关键顺序。
        iter_chat_stream 是生成器，函数体（含 urlopen）要等第一次 next() 才执行；
        如果先 send_response(200) 再进循环，Ollama 没启动/模型没装时异常是在头已经发出去之后才抛的，
        这时再 _send_json(502) 只能把整段 502 响应当正文塞进已经开始的 200 响应里，
        前端就会把协议垃圾当成译文渲染出来。
        next(it, None) 会让生成器前进到第一次 yield，正好覆盖「建连接 + 首次响应」这两步的失败窗口。
        """
        try:
            first = next(it, None)
        except urllib.error.HTTPError as e:
            self._send_json({'ok': False, 'err': _http_error_text(e, model)}, 502)
            return
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
            return
        except Exception as e:
            # 此时头还没发，回一个干净的 502 JSON 是有效的
            self._send_json({'ok': False, 'err': '无法连接本地 Ollama（' + str(e) + '）。请确认它已启动。'}, 502)
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.end_headers()   # 缓存头由 end_headers 统一给（无扩展名 → no-store）
        try:
            if first:   # 第一块已经取出来了，先补写出去再继续迭代，别漏了它
                self.wfile.write(first.encode('utf-8'))
                self.wfile.flush()
            for chunk in it:
                self.wfile.write(chunk.encode('utf-8'))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # 用户切页/关页面导致客户端断开：头已经发了，回不了错误响应，安静收摊
            self.close_connection = True
            return
        except Exception as e:
            # 迭代中途才炸：同样不能再发第二个响应（否则又是协议垃圾），记一行日志直接断
            print('[流式传输中断] ' + str(e))
            self.close_connection = True
            return

    def do_GET(self):
        # /history、/favs：数据直接读自项目目录下的同名 json（静默，前端无需选文件）
        p = self.path.split('?')[0]
        if p in ('/history', '/favs'):
            doc = _read_doc(HISTORY_FILE if p == '/history' else FAVS_FILE)
            # 连 clearedAt 一起给前端：多标签页要靠这个水位知道「别人清空过没有」
            self._send_json({'version': 1, 'clearedAt': doc['clearedAt'], 'items': doc['items']})
            return
        # /study：学习统计直接读项目目录 study.json（前端 localStorage 只作兜底）
        if p == '/study':
            self._send_json(_read_study())
            return
        if p == '/api/manifest':
            def _has(rel):
                return os.path.exists(os.path.join(DIR, rel))
            self._send_json({
                'ok': True,
                'enhanced': _has('enhanced.json'),
                'oxford': _has('oxford.json'),
                'etym': _has('etym.json'),
                'thes': _has('thes.json'),
                'ex': _has('ex.json'),
                'morph': _has('morph.json'),
                'bnc': _has('bnc.json'),
                'stress': _has('stress.json'),
                'us_ipa': _has('us_ipa.json'),
                'forms': _has('forms.json'),
                'collins': _has('collins.json'),
                'coca': _has('coca.json'),
                'utrw': _has('utrw.json'),
                'macmillan': _has('macmillan.json'),
                'mw': _has('mw.json'),
                'atlas': _has('atlas.json'),
                'atlas_media': os.path.isdir(os.path.join(DIR, 'atlas_media')),
                'dict_db': bool(_dict_db_path()),
                'dict_shards': _has(os.path.join('dict', 'index.json')),
                'ecdict': _has('ecdict.json'),
            })
            return
        # /lookup?word=xxx：按词从 dict.db（SQLite）取 ecdict/oxford/thes 三个源（2026-10-25 加）
        # 目的：前端不必再把 100MB+ 的大 JSON 整包拉进浏览器内存；按需取一个词即可。
        if p == '/lookup':
            q = parse_qs(urlparse(self.path).query)
            w = _norm_lookup_word((q.get('word') or [''])[0])
            if not w:
                self._send_json({'ok': False, 'err': '缺少 word 参数'}, 400)
                return
            dbp = _dict_db_path()
            if not dbp:
                self._send_json({'ok': False, 'err': 'dict.db 未构建'}, 200)
                return
            try:
                out = _lookup_rows(dbp, [w])
            except Exception as e:
                self._send_json({'ok': False, 'err': 'dict.db 查询失败：' + str(e)}, 500)
                return
            self._send_json({'ok': True, 'word': w, 'sources': out.get(w, {})})
            return
        super().do_GET()

    def do_POST(self):
        # 写接口先验来源：跨站页面能靠「简单请求」绕过预检把 POST 真的打进来（详见 _origin_allowed）
        if not _origin_allowed(self.headers.get('Origin'), self.headers.get('Host')):
            self.close_connection = True
            self._send_json({'ok': False, 'err': '拒绝跨站写入'}, 403)
            return
        path = self.path.split('?')[0]
        # /translate：本地 Ollama 翻译整段英文。流式返回增量译文（前端逐字显示）。
        if path == '/translate':
            ok, body = self._read_body()
            if not ok:
                return
            if not isinstance(body, dict):
                body = {}
            text = (body.get('text') or '').strip()
            if not text:
                self._send_json({'ok': False, 'err': '没有要翻译的文本'}, 400)
                return
            model = body.get('model') or OLLAMA_MODEL
            # 注意 iter_chat_stream 是生成器，这一行本身不会抛；真正的连接失败在 _stream_ollama 取第一块时爆
            self._stream_ollama(iter_chat_stream(text, model), model)
            return
        # /memo：本地 Ollama 依「单词 + 词根拆解 + 释义」生成一句记忆口诀（流式，做法同 /translate）
        if path == '/memo':
            ok, body = self._read_body()
            if not ok:
                return
            if not isinstance(body, dict):
                body = {}
            word = (body.get('word') or '').strip()
            morph = (body.get('morph') or '').strip()
            meaning = (body.get('meaning') or '').strip()
            # kind：morph=有词根拆解、etym=只有词源、plain=只有释义。标签随素材变，
            # 免得模型看见「词根词缀拆解：<一段词源故事>」就顺着编假词根。
            kind = (body.get('kind') or 'morph').strip().lower()
            if not word:
                self._send_json({'ok': False, 'err': '没有要助记的单词'}, 400)
                return
            model = body.get('model') or OLLAMA_MODEL
            # 界面语言与助记语言相反：中文界面出英文口诀、英文界面出中文口诀
            want_en = str(body.get('lang') or '').lower() == 'en'
            if kind == 'morph':
                system = MEMO_SYSTEM_EN if want_en else MEMO_SYSTEM
            else:
                system = MEMO_SYSTEM_ETYM_EN if want_en else MEMO_SYSTEM_ETYM
            label = '\n词源或来历：' if kind == 'etym' else '\n词根词缀拆解：'
            # 多义词（名词义、动词义确实不同）：一条一句话分开生成。4B 对「优先取引申义」
            # 这类软指令不敏感——只给 fling 的名词释义，它照样写 "flung open the door"；
            # 必须硬指定「这句只能当名词用」才肯写 "a summer fling"。所以不靠模型自己选，
            # 而是按词性各发一次请求，前端用「／」连起来显示（见 _dual_memo_stream）。
            groups = _memo_sense_groups(meaning) if want_en else []
            if groups:
                self._stream_ollama(_dual_memo_stream(word, groups, model, system), model)
                return
            prompt = _memo_user_prompt(word, label, morph, meaning)
            self._stream_ollama(iter_chat_stream(prompt, model, system), model)
            return
        # /explain：本地 Ollama 依「本地真实素材」写一份深度讲解（流式，做法同 /memo）
        # 素材由前端组装（它手里有 oxford/ecdict/thes/etym/ex 全部数据），这里只负责拼提示词。
        if path == '/explain':
            ok, body = self._read_body()
            if not ok:
                return
            if not isinstance(body, dict):
                body = {}
            word = (body.get('word') or '').strip()
            if not word:
                self._send_json({'ok': False, 'err': '没有要讲解的单词'}, 400)
                return
            blocks = []

            def add(label, val):
                if isinstance(val, (list, tuple)):
                    val = '\n'.join('' if x is None else str(x) for x in val if x)
                val = str(val or '').strip()
                if val:
                    blocks.append('【' + label + '】\n' + val)

            add('释义', body.get('meaning'))
            add('英文释义', body.get('meaning_en'))
            add('词性', body.get('pos'))
            add('词频', body.get('freq'))
            add('词根词缀拆解', body.get('morph'))
            add('词源', body.get('etym'))
            exs = []
            for e in (body.get('examples') or []):
                if not isinstance(e, (list, tuple)) or not e:
                    continue
                en = str(e[0] or '').strip()
                zh = str(e[1] or '').strip() if len(e) > 1 else ''
                if en:
                    exs.append(en + (' —— ' + zh if zh else ''))
            add('例句素材（来自词典，可能只是片段）', exs)
            add('搭配素材（词典里的短语，可直接用作【常见搭配】）', body.get('colloc'))
            add('易混辨析素材（来自权威同义辨析词典，可直接用来写【易混词】）', body.get('nuances'))
            add('同义词', body.get('syn'))
            add('反义词', body.get('ant'))
            if not blocks:
                self._send_json({'ok': False, 'err': '没有可用素材（这个词本地查不到释义/例句/词源）'}, 400)
                return
            want_en = str(body.get('lang') or '').lower() == 'en'
            prompt = ('单词：' + word + '\n\n【素材】\n' + '\n'.join(blocks)
                      + '\n\n请按系统提示的格式，只依据上面这份素材写讲解。')
            model = body.get('model') or OLLAMA_MODEL
            self._stream_ollama(iter_chat_stream(prompt, model, EXPLAIN_SYSTEM_EN if want_en else EXPLAIN_SYSTEM), model)
            return
        # /lookup（POST {words:[...]}）：批量按词取。前端不再整包加载 ecdict，
        # 改在查词前把要用的词一次取回来（段落模式一段话、历史清理一批词都只走一个请求）。
        if path == '/lookup':
            ok, body = self._read_body()
            if not ok:
                return
            if not isinstance(body, dict):
                body = {}
            words = body.get('words')
            if isinstance(words, str):
                words = [words]
            if not isinstance(words, list):
                self._send_json({'ok': False, 'err': 'words 必须是数组'}, 400)
                return
            norm, seen = [], set()
            for w in words[:300]:        # 单次上限 300 词：够一整段文章，也不至于被灌满
                k = _norm_lookup_word(w)
                if k and k not in seen:
                    seen.add(k)
                    norm.append(k)
            if not norm:
                self._send_json({'ok': False, 'err': '没有有效的 words'}, 400)
                return
            dbp = _dict_db_path()
            if not dbp:
                self._send_json({'ok': False, 'err': 'dict.db 不存在，请先运行 python build_dict_db.py'}, 500)
                return
            try:
                self._send_json({'ok': True, 'sources': _lookup_rows(dbp, norm)})
            except Exception as e:
                self._send_json({'ok': False, 'err': 'dict.db 查询失败：' + str(e)}, 500)
            return
        # /study：与磁盘旧统计按天取较大值后写入（幂等，可重复提交）
        if path == '/study':
            ok, body = self._read_body()
            if not ok:
                return
            try:
                with _STUDY_LOCK:
                    merged = _merge_study(_read_study(), body)
                    _write_doc(STUDY_FILE, merged)
                self._send_json({'ok': True, 'days': merged['days'], 'life': merged['life']})
            except Exception as e:
                self._send_json({'ok': False, 'err': str(e)}, 500)
            return
        # /history、/favs：与磁盘旧数据合并后写入（不是整表覆盖，见 _merge_items 的说明）
        if path in ('/history', '/favs'):
            ok, body = self._read_body()
            if not ok:
                return
            if isinstance(body, dict):
                items = body.get('items', body)
                cleared_at = _as_ms(body.get('clearedAt'))   # 前端「清空」时带上，作为跨标签页的水位
                reset_cleared = bool(body.get('resetCleared'))
            else:
                items = body          # 老前端直接发裸数组，兼容
                cleared_at = 0
                reset_cleared = False
            if isinstance(items, list):
                try:
                    merged = _merge_items(HISTORY_FILE if path == '/history' else FAVS_FILE, items, cleared_at, reset_cleared)
                    # 把合并结果回给前端，方便它把本地快照对齐成合并后的状态
                    self._send_json({'ok': True, 'items': merged})
                except Exception as e:
                    self._send_json({'ok': False, 'err': str(e)}, 500)
            else:
                self._send_json({'ok': False, 'err': 'bad items'}, 400)
            return
        self.send_error(405)


def _host_port(value, default_port):
    """把 Origin / Host 归一成可比较的 (主机名, 端口)。畸形或解析不出主机时返回 None。

    Host 头是 "主机[:端口]" 没有 scheme，补个 // 当 URL 解析才能正确处理 IPv6 的 []。
    """
    try:
        u = urlsplit(value)
        host = (u.hostname or '').lower()
        if not host:
            return None
        return host, (default_port if u.port is None else u.port)
    except ValueError:      # 端口写成非数字等畸形情况
        return None


def _origin_allowed(origin, host_header):
    """只拦「带了 Origin 头、且来源不是本服务自己」的写请求。

    为什么需要：服务绑在 0.0.0.0 上，浏览器里一个恶意页面用 Content-Type: text/plain
    发跨域 POST 属于「简单请求」，不触发预检，但请求会**真的打到服务端**（CORS 只挡响应读取，
    挡不住副作用）—— 足够把用户的查词记录清空或覆盖。所以有副作用的接口必须自己看一眼来源。
    为什么这么松：
      · 没带 Origin 一律放行 —— curl、某些同源场景本来就不带，强制要求会把正常调用挡在门外；
      · 本机回环（localhost / 127.0.0.1 / [::1]）放行 —— 页面可能是这三种写法里的任意一种；
      · Origin 的主机:端口 == 本次请求 Host 的主机:端口 也放行 —— 用户拿局域网 IP
        （http://192.168.x.x:8756）或手机访问时，同源 POST 的 Origin 就是那个 IP，
        不放行的话历史和收藏都存不进去；
      · 不动绑定地址 —— 改成只听 127.0.0.1 就等于砍掉局域网访问这个用法。
    这一条为什么安全：Origin 由浏览器按「页面来源」写、Host 由浏览器按「请求目标」写，
    页面脚本两个都伪造不了；想让两者相等，页面就必须是本服务自己发出去的 —— 那就是同源。
    端口也要一起比：同 IP 不同端口是**不同的源**（http://x:9999 上的页面发来的请求该拒），
    而正常的同源请求两边端口永远一致（浏览器要么都带、要么都省），不会误伤。
    注意这里比的是「主机:端口」而不是完整 URL —— 页面 http:// 而请求 https:// 之类的
    scheme 差异本服务不会出现（它只跑 http）。
    """
    if not origin:
        return True
    o = _host_port(origin, 443 if origin.lower().startswith('https:') else 80)
    if o is None:
        return False         # Origin 是 null / 畸形 → 当外站处理
    if o[0] in ('127.0.0.1', 'localhost', '::1'):
        return True
    return o == _host_port('//' + (host_header or ''), 80)


def _http_error_text(e, model):
    """从 Ollama 的 HTTPError 里挖出人话错误信息（原来 /translate 和 /memo 各抄了一遍，抽出来）。"""
    try:
        err = json.loads(e.read().decode('utf-8')).get('error', str(e))
    except Exception:
        err = str(e)
    if 'not found' in err.lower():
        err = '本地还没装这个模型，请先在命令行运行：ollama pull ' + model
    return err


# ---------- 多义词助记：按词性各生成一句 ----------
# 只认这些词性标记；「；」是释义数据里义项之间的分隔符。
_SENSE_RE = re.compile(r'(?:^|；)\s*(vt|vi|v|n|adj|adv)\.\s*')
_POS_RULE = {
    'n': ' IMPORTANT: in this sentence "{word}" must be used as a NOUN (like "a summer fling"), never as a verb.',
    'v': ' IMPORTANT: in this sentence "{word}" must be used as a VERB (like "he flung the ball"), never as a noun.',
}


def _memo_user_prompt(word, label, morph, meaning):
    p = '单词：' + word
    if morph:
        p += label + morph
    if meaning:
        p += '\n释义：' + meaning
    return p


def _memo_sense_groups(meaning):
    """把「v. 猛投；…；n. 短暂的放纵；…」切成 [(词性, 义项), …]。

    只有同时存在名词义和动词义、且两边内容确实不同时才返回两组；
    requisition 那种 n./vt. 都是「正式要求；征用」的（一边包含另一边）不拆，
    否则会生成两条几乎一样的句子。
    """
    meaning = meaning or ''
    marks = list(_SENSE_RE.finditer(meaning))
    if len(marks) < 2:
        return []
    groups = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(meaning)
        text = meaning[m.end():end].strip().strip('；').strip()
        if text:
            groups.append((m.group(1), text))
    noun = next((g for g in groups if g[0] == 'n'), None)
    verb = next((g for g in groups if g[0] in ('v', 'vt', 'vi')), None)
    if not noun or not verb:
        return []
    if noun[1] in verb[1] or verb[1] in noun[1]:
        return []
    return [noun, verb]   # 名词义在前：考试里更值钱的通常是引申出来的名词义


def _dual_memo_stream(word, groups, model, system):
    """两个义项各调一次 Ollama，用「／」连成一条流。

    _stream_ollama 会先取第一块再发响应头，所以第一次请求的连接失败仍能回 502；
    第二次失败时头已经发出去了，只能把提示写进正文（不让异常冒到 handler）。
    """
    for i, (pos, sense) in enumerate(groups):
        if i:
            yield ' ／ '
        # 分条时故意不带词根拆解：fl(快速移动)+ing 这类词源信息会把 4B 又拽回动词义，
        # 实测带上它时「这句必须当名词」的硬规则会被无视（fling 三条全写成 flung…）。
        prompt = '单词：' + word + '\n释义：' + pos + '. ' + sense
        rule = _POS_RULE['n' if pos == 'n' else 'v'].replace('{word}', word)
        try:
            yield from iter_chat_stream(prompt, model, system + rule)
        except Exception:
            yield '（这一义项没生成出来，点「重新生成」再试）'


def iter_chat_stream(text, model, system=None):
    """流式调本地 Ollama，逐块 yield 增量文本（默认按整段翻译任务）。
       连接/加载失败抛异常（此时 HTTP 头未发，调用方可回 JSON 错误）。"""
    payload = {
        'model': model,
        'stream': True,
        # 不传 think 参数：默认模型是非思考版，传了也被忽略；不传还能天然避开
        # 思考版 qwen3:4b 上 think:false 失效（推理混进译文）那个坑，见 ollama#13154。
        'messages': [
            {'role': 'system', 'content': system or TRANSLATE_SYSTEM},
            {'role': 'user', 'content': text},
        ],
        # 交给 Ollama 自动分配。旧版(0.32.x)+旧驱动下 1060 的 GPU 推理会崩(0xc0000005)，
        # 故曾写死 num_gpu:0 强制 CPU；2026-09-23 在 Ollama 0.34.3 + 驱动 582.66 下实测 GPU 正常
        # (100% GPU，12 token 0.29s)。若日后又崩，这里加回 'options': {'num_gpu': 0} 即可。
    }
    req = urllib.request.Request(
        OLLAMA_URL + '/api/chat',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    # 超时只能给**一个数字**（urllib 不像 requests 支持 (connect, read) 元组）：
    # 写成元组会直接抛 "'tuple' object cannot be interpreted as an integer"，
    # 又被 _stream_ollama 包成"无法连接本地 Ollama"——误导排查（2026-10-22 修）。
    # 本机 Ollama 没启动时 connect 会立刻 ECONNREFUSED，不依赖超时；故这里放宽到 300s 供长文流式。
    resp = urllib.request.urlopen(req, timeout=300)
    for raw in resp:
        line = raw.decode('utf-8').strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get('error'):
            raise RuntimeError(obj['error'])
        c = (obj.get('message') or {}).get('content', '') or ''
        if c:
            yield c
        if obj.get('done'):
            break


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip


def main():
    os.chdir(DIR)
    ip = get_ip()
    url = f'http://localhost:{PORT}/index.html'
    try:
        httpd = _Server(('0.0.0.0', PORT), Handler)
    except OSError as e:
        # 端口已被占用：多半是之前启动的服务还开着
        if e.errno == 10048:
            print('=' * 50)
            print('端口 ' + str(PORT) + ' 已被占用——分析器可能已在运行。')
            print('直接访问: ' + url)
            print('如需重启，请先关闭之前的黑色窗口。')
            print('=' * 50)
            if os.environ.get('WR_NO_BROWSER') != '1':
                webbrowser.open(url)
            return
        raise
    with httpd:
        print('=' * 50)
        print('词根词缀分析器 已启动')
        print('  本机访问: ' + url)
        print('  局域网访问: http://' + ip + f':{PORT}/index.html')
        print('  关闭窗口即退出服务')
        print('=' * 50)
        # 延迟打开浏览器，等服务就绪（测试/容器/后台跑时用 WR_NO_BROWSER=1 或 PORT 关掉）
        if os.environ.get('WR_NO_BROWSER') != '1' and not os.environ.get('PORT'):
            threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
