# 词根词缀分析器

[![Download](https://img.shields.io/github/v/release/whiteian45-sudo/wordroot-analyzer?label=download&color=brightgreen)](https://github.com/whiteian45-sudo/wordroot-analyzer/releases/latest)

> **不想 clone？** 直接下载 [最新离线包](https://github.com/whiteian45-sudo/wordroot-analyzer/releases/latest)，解压后双击 `start.bat`（需要 Python 3，无需安装第三方库）。

一个本地英语查词工具：输入单词，拆出它的前缀 / 词根 / 后缀，解释每部分什么意思，顺带看词源演变和同根词，并围绕「背单词」做了词频分级、例句检索和 FSRS-6 间隔重复复习。

```
transport → trans-(横穿) + port-(搬运)
          → transport ← 拉丁语 transportare（运送过去）
```

![界面预览](docs/screenshot.png)

> 查词卡片（词素 / 构词层 / 词源三列表）、右栏同源词 / 近反义词与「深度讲解」抽屉。界面为纸感排印，字体全部本地自托管，断网也能保持原样。

维护文档：[DATA.md](DATA.md)（数据地图 / 许可 / morph.json 重建） · [维护规范.md](维护规范.md)（改动流程 / 词根新增 / 提交与编码约定）。

## 怎么跑

需要 Python 3，不需要装任何第三方库。

```bash
git clone https://github.com/whiteian45-sudo/wordroot-analyzer.git
cd wordroot-analyzer

# Windows
start.bat

# 其他系统
python server.py
```

启动后浏览器会打开 `http://localhost:8756`。`start.bat` 还会顺带另开一个「Kokoro TTS」窗口（高音质发音服务，可选，没装依赖也不影响主服务）；关掉主服务那个窗口即退出，TTS 窗口单独关。

注意：不要直接双击 `index.html`，file:// 协议下浏览器会拦 fetch，跑不起来，必须走 server.py。

## 功能

**查词**

- 词根词缀分解：词素 / 构词层 / 词源三列合一——三色标注词素，构词层给顺序和词性，词源列给「← 语言 原词」；有 `morph.json` 时优先采用开放词源/词法数据验证过的拆解（约 23 万词），带构词树（前缀/后缀的附着顺序），缺词回落规则引擎
- 音标：英音 / 美音分行内分标签（沿用释义词性胶囊样式），和重音提示同一行；全量词的美音本地有 `us_ipa.json` 时自动补全，ECDICT 老式音标记号在渲染层转成标准 IPA
- 派生词族：数据层带 OEWN/UniMorph 派生关系，卡片底部可点击跳转（nationalize ↔ nationalization、footballer ↔ football）；词光区块里的「词族」来自 Word Atlas，是另一套数据
- 词源(Etymonline)：保留整段词源叙述；逐词素的来源已经并入上面的三列表
- 同源词 / 同根词 / 同缀词：点一下跳到同词素的其他词
- 同义词辨析：卡片底部给同义词组的共性说明与逐词差异（来自 USE THE RIGHT WORD），一个词属于多组时全部列出；深度讲解也会优先引用这份辨析素材
- 词频与语域徽章：卡片词头显示 BNC-COCA 千词族等级、COCA 语料库排名与主要语域（学术/口语/文学/新闻/期刊）
- 常见误用与搭配：麦克米伦的 *Get it right* 误用提醒（正误对照）和高频搭配、柯林斯搭配模式、韦氏派生词形
- 拼写纠错：查不到的词会提示相近候选（比如 recieve → receive）
- 段落模式：贴一段话，点词看拆解，结果在右侧抽屉里展开
- 短语卡：输入 `give up` 这类短语，给中文释义并反查库里含它的例句
- 词光数据块：词卡底部补 CEFR 分级、话题、义项（中英）、常用搭配、词族、雅思语境例句、用法提示，以及插画和英美音（媒体需本地下载）

**学习**

- 词根目录：浏览内置词素表，看每个词根 / 前缀 / 后缀带哪些词；支持「列表 / 星图」两种模式——星图以词根为中心，画出拉丁/希腊语源词、同源词根和派生词，可拖拽、滚轮缩放、点单词看词卡、保存 PNG
- 词频目录：按 BNC-COCA 1k–9k 千词族分级浏览；切到「词光分级」还能按 CEFR（A1–C2）+ 19 个话题浏览，并从当前筛选里随机抽 20 个词自测
- 例句搜索：在库里的全部例句中检索
- 今日学习：到期词（默认最多 40 张，可在 ⚙ 里调 20 / 40 / 60 / 100 / 全部）+ 每日新词；新词优先按「今日设置」里的起点 CEFR / 话题从词光词库选，不够再退 BNC 3k–9k
- 四种题型：选义 / 听音辨词 / 拼写 / 闪卡；可以锁定单一题型，混合模式按记忆稳定度自动换题
- FSRS-6 间隔重复：和 ts-fsrs 同一套默认参数，按「快要忘了」排期；新词第一次评完统一第二天再见
- 学习统计：只算第一次作答，答错后换题型补看的那次不重复计分，所以正确率不会被重做刷高；统计存项目目录 `study.json`，启动时与浏览器 localStorage 按天取较大值合并
- 收藏 / 查词记录：自动存到项目目录，不弹窗问存哪；导出 / 导入会连学习统计一起带走

**其它**

- 发音：内置浏览器语音，可选接 Kokoro 高音质引擎（见下）
- 中文 / English 界面切换，字号 / 行距 / 主题设置
- 快捷键：**直接敲字母就开始查新词**（焦点不在输入框时，字母直接落进搜索框，不用先按 `/`），`/` 聚焦搜索框，空格朗读当前词（Shift+空格 慢速），`[` `]` 上一个 / 下一个词，`Alt+←` 退回上一个词；复习中 空格 / Enter 揭晓或翻页，选择题 / 听音题 `1`–`4` 选选项，闪卡 `1` 忘了、`2` 还行、`3` 轻松

## 发音（可选）

不装任何东西也能用浏览器自带的语音点 🔊 朗读。想要更自然的音质可以装 [Kokoro](https://github.com/hexgrad/kokoro)：

```bash
pip install kokoro soundfile torch --index-url https://download.pytorch.org/whl/cpu
# 首次运行自动下载模型到用户目录缓存（约 300MB，需联网）
```

装好后 Windows 下不用管：`start.bat` 会自动另开一个「Kokoro TTS」窗口跑它（端口 8757），也可以单独双击 `tts_start.bat`；其他系统手动 `python tts_server.py`。

Kokoro 没装或没启动时，页面会自动退回浏览器内置发音，不报错。

Windows 上 `tts_start.bat` 按「独立 GPU 环境 → 装了 Kokoro 的 Python 环境 → 系统 Python」三级回退找解释器，
起哪个都行；它开的那个黑窗口第一行会打印**推理设备（GPU 显卡名 / CPU）**，怀疑"怎么变慢了"先看这行。
有 N 卡且走 GPU 时比 CPU 快约 6 倍（整段 260 字符 8.3s → 1.1s）。

装 CUDA 版 torch 有个坑：**Pascal 架构老卡（GTX 10 系，sm_61）只能用 CUDA 12.6 构建的 torch ≤ 2.7.x**，
装了 2.8+ 会报 `no kernel image is available`；下载走阿里云镜像 `mirrors.aliyun.com/pytorch-wheels/cu126/` 比官方源快。

## 本地 AI（可选）

「深度讲解」「AI 助记」「🌐 译整段」这三个按钮走本地大模型（[Ollama](https://ollama.com)），不联网、不出本机：

```bash
# 1. 装 Ollama（官网下载安装，装完保持后台运行）
# 2. 拉模型（约 2.5GB）
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

Ollama 默认监听 `127.0.0.1:11434`。server.py 默认用上面这个模型，想换别的设环境变量 `OLLAMA_MODEL` 覆盖即可。

- **深度讲解**：对当前词写一份教学性讲解（释义、搭配、语域、易混词辨析、例句）。释义和例句优先取自本地词典素材，素材不够的句子由模型补齐。
- **AI 助记**：根据「单词 + 词根拆解 + 释义」编一句好记的口诀。
- **译整段**：把段落模式里的整段英文翻成中文，流式输出。

没装 Ollama 时这三个按钮点了会提示连接失败，其余功能完全不受影响。

## 数据结构

查词按这个顺序来，命中一层就停：

| 数据 | 规模 | 内容 | 在仓库里？ |
|---|---|---|---|
| `enhanced.json` | 约 1.4 万词 | 考试常见词：音标、中英释义、词根分解、词源、例句 | ✅ 14MB |
| `bnc.json` | 约 4.3 万词形 | BNC-COCA 词频分级（1k–9k 千词族），卡片右上角的 `BNC 3k` 徽章 | ✅ 500KB |
| `atlas.json` | 7298 词 | 词光：CEFR / 话题 / 义项（中英）/ 搭配 / 词族 / 雅思例句 / 提示 / 媒体位 | ✅ 6.5MB |
| `atlas_media/` | 约 500MB（全量） | 词光的插画、缩略图、英美音、例句朗读；`wr_atlas_media.py` 下载 | ❌ |
| `stress.json` | 约 7 万词 | 主重音位置（音标重音提示） | ✅ 900KB |
| `oxford.json` | 约 14.7 万条 | 牛津高阶9：词性、中英释义、例句 | ❌ |
| `etym.json` | 约 5 万词 | Etymonline 词源 | ❌ |
| `thes.json` | 约 7.3 万词 | 近义词 / 反义词 | ❌ |
| `ex.json` | — | 朗文 / 柯林斯补充例句 | ❌ |
| `us_ipa.json` | 约 12.6 万词 | 美音音标 | ❌ |
| `forms.json` | — | 词形屈折变化与反查（过去式 / 分词 / 比较级 / 复数） | ❌ |
| `collins.json` | — | 柯林斯星级词频 / 语法搭配模式 / 整句双解 | ❌ |
| `coca.json` | 约 5.4 万词 | COCA 60000 词频排名、主要语域与占比、词性 | ❌ |
| `utrw.json` | 896 组 / 5011 词 | USE THE RIGHT WORD 同义词组、共性说明与逐词差异 | ❌ |
| `macmillan.json` | 540 词 | 麦克米伦 *Get it right* 误用提醒与高频搭配 | ❌ |
| `mw.json` | 约 2.35 万词 | 韦氏高阶词性、派生词形与同义指向 | ❌ |
| `ecdict.json` | 约 76 万词 | 全量英汉词典，兜底用 | ✅ 64MB |
| `dict.db` | 约 98 万条 | 由 `build_dict_db.py` 把 ecdict / oxford / thes 转成的 SQLite，供 `/lookup` 按词秒查 | ❌ |
| 内置规则引擎 | — | 词根词缀表（词根 3145 条 + 前缀 / 后缀 / 基本词表）和逐词切分表（5668 条），全在 `index.html` 里，最后兜底 | ✅ |

`history.json` / `favs.json` / `study.json` 是查词记录、收藏与学习统计，运行时由本地服务自动写在项目目录，属于个人数据，不进仓库。

全量词典有三条路，启动时自动挑：

1. **按需**（默认，推荐）：项目目录下有 `dict.db` 就只读它 —— 启动不加载全量词典，查词时按词向 `/lookup` 取一条（35 万条短语、40 万条长尾词都在库里）。实测首屏 2.2s、常驻堆只有几十 MB。
2. **整包**：没有 `dict.db`（刚 clone、还没建库）就照旧把 `ecdict.json` 读进内存，功能完全一样，只是慢（实测 5.5s、常驻堆 400MB+）。
3. 整包模式下若还有 `dict/` 分片（`tools/oneoff/split_ecdict.py` 生成）就逐片解析，避免一次性解析卡住输入；分片纯属派生物，删掉不影响任何功能。

建库只要一步（约 1 分钟，自带 20 词抽样对拍）：

```bash
python build_dict_db.py
```

`dict.db` 是本地派生物（166MB），已在 `.gitignore` 里，换机重建即可；删掉它会自动退回整包模式。

### 词光数据（可选）

`atlas.json`（6.5MB）随仓库提供，卡片底部的分级/搭配/词族/雅思例句块开箱即用。插画和录音体积大，不进仓库，需要时本地下载：

Windows 直接双击 **`下载词光素材.bat`** 即可（默认走 10808 代理）。也可以手动跑：

```bash
# 全量约 500MB，16 线程，断点续跑；需要代理先设 HTTPS_PROXY
python -I wr_atlas_media.py --workers 16

# 只下插画和单词发音，不下例句朗读
python -I wr_atlas_media.py --kinds img,uk,us
```

没下载媒体也能用：插画自动隐藏，英美音和例句朗读回退到浏览器语音 / Kokoro。

从上游词库重建 `atlas.json`（需要先拿到上游的 `data/word-atlas.json` 和 `public/atlas/index.json`）：

```bash
python -I wr_atlas_build.py <上游>/data/word-atlas.json atlas.json --index <上游>/public/atlas/index.json
```

### 拆解是哪儿来的（口径说明）

卡片上的拆解有三个来源，可靠程度不一样，别混成一个数字看：

| 来源 | 规模 | 说明 | 例子 |
|---|---|---|---|
| 规则引擎 | — | 按前缀 / 词根 / 后缀表加变形还原规则**现场拆** | `abstractions → abs + tract + ion + s` |
| 逐词切分表 `WORD_SPLIT` | 5668 词 | 逐词写死的切分，只在该词命中时生效，不参与别的词的拆解 | `observation → ob + serv + ation` |
| 整词当基本词 | — | 英语里的简单词本身不再往下拆，卡片直接当「基本词」显示 | `apple` / `able` / `wage` |

第三个来源只是「没得拆」，不算拆解；第二个虽然是数据但确实给出了正确切分。
`node test_decompose.js --audit` 现在分三行报数（未拆出 / 预置表给出 / 规则引擎真拆），
不把预置表命中算成引擎能力。

## 数据来源

- 词根词缀表和拆解引擎是项目自己写的
- `ecdict.json` 来自 [skywind3000/ECDICT](https://github.com/skywind3000/ECDICT)（MIT）
- `enhanced.json` 在 ECDICT 基础上整理扩充，词源演变链是自己整理的
- `bnc.json` 来自 [The BNC-COCA Lists](https://github.com/wen-zhi/the-bnc-coca-lists) —— Paul Nation 编制的学术词频表（按词族分级），公开发布，可随仓库分发
- `stress.json` 由 CMU 发音词典（CMUdict，BSD 许可）派生，标注主重音位置，可随仓库分发
- `atlas.json` / `atlas_media/` 来自 [designfuchen/word-atlas](https://github.com/designfuchen/word-atlas)，内容以 **CC BY 4.0** 提供，署名 “Word Atlas contributors”；本项目做了字段裁剪、键名归一和合并，未逐条人工审校。插画与录音不随仓库分发，由 `wr_atlas_media.py` 按需下载
- `morph.json` 由 `wr_build_morph.py` 从 [etymology-db](https://github.com/droher/etymology-db)（**CC BY-SA 3.0**，基于 Wiktionary）、[Open English WordNet 2025](https://en-word.net/)（**CC BY 4.0** + Princeton WordNet License）、[MorphoLex-en](https://github.com/hugomailhot/MorphoLex-en)（**CC BY-NC-SA 4.0**，非商业 + 相同方式共享）、[UniMorph English](https://github.com/unimorph/eng)（**CC BY-SA 3.0**）和 [kaikki.org](https://kaikki.org/dictionary/English/index.html) 英文 Wiktionary 提取（**CC BY-SA 3.0 + GFDL**，只取经 OEWN 词族/实词校验的严格子集）生成：先按真实词源关系取出词根/词缀/复合成分，再用英文拼写规则做表面重建校验（e-drop、y→i、-able/-ible + -ity 等），只有能拼回原词的才落库；随后递归展开已知派生词（nationalization → nation+al+ize+ation）。MorphoLex 补常见派生词，只用于本地非商业使用。约 23 万词；置信度按 enhanced 精修链 / BNC / atlas / OEWN 校准，低于 0.85 的冷僻条目在 App 里回落到规则引擎；常用词还附 OEWN/UniMorph 派生词族，只保留常用词集合内的直接派生（过滤冷僻/间接噪音），卡片里显示「派生词族」。`--emit-tree` 会为词条附带构词树（第 6 个元素），卡片优先用它展示前缀/后缀附着顺序。本地生成、**不入库**（见 `.gitignore`），缺了整体回落到规则引擎
- **标 ❌ 的几个文件没有放进仓库**：`oxford.json` / `etym.json` / `thes.json` / `ex.json` / `forms.json` / `collins.json` / `coca.json` / `utrw.json` / `macmillan.json` / `mw.json` 都是从商业版权词典（牛津高阶、Etymonline、朗文、柯林斯、COCA、Macmillan、Merriam-Webster、USE THE RIGHT WORD 等）派生的，公开分发不合适；`us_ipa.json` 的数据源本身是公开仓库，只是配套脚本没打包。这些本地文件分别由 `wr_extract_*.py` 从本地 MDX 提取，命令和字段说明见 `DATA.md` 与各脚本头部。`us_ipa.json` 缺失只保留英音。

缺了它们**不影响启动和核心功能** —— 拆解（引擎 + 词根表）、释义与音标（靠 `enhanced` + `ecdict`）、同根词、拼写纠错、段落模式、发音都正常。前端对每个数据文件是单独容错的，缺了只是对应区块不显示：

| 缺的文件 | 少掉的功能 |
|---|---|
| `oxford.json` | 牛津词卡（词性 / 中英释义 / 例句） |
| `etym.json` | 「词源」区块 |
| `thes.json` | 「近义词 / 反义词」 |
| `ex.json` | 朗文 / 柯林斯补充例句 |
| `us_ipa.json` | 美音音标（只保留英音） |
| `forms.json` | 词形屈折变化表与反查 |
| `collins.json` | 柯林斯星级、语法搭配模式、整句双解 |
| `coca.json` | COCA 排名与语域徽章、词频排序校准、讲解素材里的 COCA 语域 |
| `utrw.json` | 同义词辨析区块与深度讲解的易混辨析素材 |
| `macmillan.json` | 常见误用提醒（Get it right）与高频搭配 |
| `mw.json` | 韦氏词性、派生词形与同义指向（词性回落与派生候选） |
| `bnc.json` | 词频目录、BNC 词频自测 |
| `atlas.json` | 词光数据块（分级 / 搭配 / 词族 / 雅思例句）、词光分级目录 |
| `atlas_media/` | 卡片里的插画不显示；英美音、例句朗读回退到 TTS |
| `morph.json` | 数据优先的词根/词缀/复合拆解（约 23 万词）与构词树；缺了全部回落到规则引擎 |
| `stress.json` | 重音位置提示 |

想用上全部功能，可以自备这些数据，或者换成开放许可的数据源（[Wiktionary](https://kaikki.org/dictionary/English/)、WordNet 等）自己重建。

**形态数据 `morph.json`（本地）**：不入库，缺失时自动回落到规则引擎。重建链路是 `wr_morph_prepare.py`（生成 target/OEWN 中间表）→ `wr_extract_kaikki.py`（流式提取 kaikki）→ `wr_build_morph.py`（合并五套开放数据、表面重建校验、置信度校准、词族过滤，`--emit-tree` 附带构词树）；依赖见 `requirements-morph.txt`，完整命令见 `DATA.md`。

## 开发 / 回归

改拆解引擎或词素表后跑一遍回归（Windows 直接双击 `回归.bat`，等价于依次执行下面七条）：

```bash
node test_decompose.js --guard         # 守护清单：1061 个已验证词的拆解结果不许回退
node test_decompose.js --audit --brief # 词源审计：以 enhanced 自带词源为基准，分层看总量
node test_health.js                    # 一体化体检：表完整性、原型链、渲染冒烟、覆盖率、性能
node test_authority.js                 # 权威优先级：WORD_SPLIT 与 morph 数据层不被改写
node test_lookup.js                    # 查词辅助：拼写纠错、BNC 排序、词形还原边界
node tests/enhancements.test.js        # 词根增强纯逻辑单元测试
python -m unittest discover -s tests -p "test_*.py"   # morph 构建脚本单元测试
```

前五条的职责：`--guard` 防回归（任何一批改动不许把已验证的词改坏）、`--audit` 看进度、
`test_health.js` 防脏数据（重复 key、原型链 `constructor` 陷阱、行尾混用、渲染冒烟）、
`test_authority.js` / `test_lookup.js` 防止数据层被评分/词性改写和查词辅助回归。
任何一批改动回归不过就回滚，这是既有惯例。

CI 模板在 `ci/check.yml`（许可审计 → 守护 → 体检 → 审计 → 权威优先级 → 查词辅助 → 两个单元测试）。GitHub 只允许带 `workflow` 权限的 token 推送 `.github/workflows/`，当前 token 没这个权限；需要时把它复制成 `.github/workflows/check.yml` 再推。

**行尾**：`index.html` 必须全 CRLF —— 补丁脚本按 CRLF 切片，`test_health.js` 也会把孤立 LF
当致命错误。仓库内归一化成 LF 存、检出一律还原成 CRLF（见 `.gitattributes`），
所以克隆下来和提交前都是 CRLF，别用会写出 LF 的工具直接改它。

配套工具：

| 文件 | 用途 |
|---|---|
| `test_decompose.js` | 查单词拆解（`node test_decompose.js word`）；`--diff` 对比 git HEAD 全量 diff；`--enhanced` 查兜底误触发；`--audit` 分层审计并列出低匹配词 |
| `test_health.js` | 一体化体检，退出码非 0 表示有致命问题 |
| `test_ui.js` | 真机 UI 验证（需主服务在跑 + Chrome） |
| `test_lazy.js` | 按需词典 / 自动纠错 / 直接输入 的端到端验证（需主服务在跑 + Chrome） |
| `test_atlas.js` | 词光词库结构、媒体覆盖、与 enhanced 重合度体检 |
| `test_authority.js` | 权威优先级：WORD_SPLIT 与 morph 数据层的读法不得被评分/词性接管改写 |
| `test_lookup.js` | 拼写纠错召回、BNC 排序、词形还原 `lemmaOf` 边界 |
| `wr_enhancements.js` | 浏览器 / Node 共用的纯逻辑：线性 SVG 图标、构成逻辑清洗、学习统计、每日词根、词素提示、词光倒排索引、构词树排序 |
| `tests/enhancements.test.js` | `wr_enhancements.js` 的单元测试（`node tests/enhancements.test.js`） |
| `tests/test_wr_build_morph.py` | `wr_build_morph.py` 的单元测试（前缀同化、拉丁词干交替、构词树） |
| `wr_atlas_build.py` | 从上游 `word-atlas.json` 生成 `atlas.json`（含媒体位标记） |
| `wr_atlas_media.py` | 下载插画 / 英美音 / 例句朗读到 `atlas_media/`，支持断点续跑 |
| `wr_morph_prepare.py` | 从 enhanced/BNC/atlas + OEWN 原始目录生成 target / OEWN 中间表 |
| `wr_extract_kaikki.py` | 流式扫描 kaikki 英文 JSONL，按目标词提取拆解候选/词族（本地大文件） |
| `wr_extract_coca.py` | 从本地 COCA 60000 MDX 提取词频排名/语域/词性到 `coca.json` |
| `wr_extract_utrw.py` | 从本地 USE THE RIGHT WORD MDX 提取同义辨析组到 `utrw.json` |
| `wr_extract_macmillan.py` | 从本地 Macmillan 2e MDX 提取误用提醒与搭配到 `macmillan.json` |
| `wr_extract_mw.py` | 从本地韦氏高阶 MDX 提取词性/派生词形/同义指向到 `mw.json` |
| `wr_build_morph.py` | 合并 etymology-db/OEWN/MorphoLex/UniMorph/kaikki，生成 `morph.json`（本地不入库） |
| `wr_license_audit.js` | 提交前扫描 `git ls-files`，防止版权/本地数据入库（CI 也跑） |
| `tune_scoring.js` | 拆解评分调参实验（结论：调参解不了误拆，靠拦截表） |
| `guard_words.json` | 守护清单数据（1061 词） |
| `docs/audit_report.md` | `--audit` 的输出存档 |
| `wr_gap_batch.js` | 缺口词注入批次：自动挑「拆不出」的词、加整词词根、自带自测（由无到有>0、丢失=0 才写盘） |
| `wr_split_table.js` | 从 enhanced 词源链生成逐词切分表 `WORD_SPLIT` |
| `wr_verify.js` / `wr_left_diag.js` | 批次结果校验 / 剩余缺口分诊 |
| `wr_batch.ps1` | 批处理循环驱动（一批一提交，三查不过自动回滚） |
| `wr_webster*.js` | Webster 词表体检（常见词漏拆筛查） |
| `docs/进展与恢复指南.md` | 上次会话的进度快照与恢复步骤（跑批次前先看它） |

## License

本项目自己的代码以 MIT 许可发布，全文见 [LICENSE](LICENSE)。

随仓库分发的数据文件（`ecdict.json` / `bnc.json` / `stress.json` / `atlas.json` 等）各有自己的来源与许可，见上面「数据来源」一节。`atlas.json` 与本地下载的 `atlas_media/` 内容来自 Word Atlas，采用 CC BY 4.0，署名 “Word Atlas contributors”。
