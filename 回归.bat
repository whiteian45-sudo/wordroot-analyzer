@echo off
rem 一键回归（2026-10-03 新建）：改完引擎/词素表/数据后先跑这个
rem   1) 拆解回归：guard_words.json 里的期望
rem   2) 审计：用 enhanced 的真实词源当基准，看完整拆解/低匹配数
rem   3) 体检：表完整性 + 原型链 + 危险词 + 渲染冒烟 + 覆盖率 + 性能
rem   4) 权威优先级：WORD_SPLIT 与 morph 数据层读法不得被评分/词性接管改写
rem   5) 查词辅助：拼写纠错、BNC 排序、词形还原边界
rem   6) 词根增强纯逻辑单元测试
rem   7) morph 构建脚本单元测试
cd /d "%~dp0"
echo.
echo ==== 1/7 拆解回归（守护清单）====
node test_decompose.js --guard
echo.
echo ==== 2/7 词源审计（只看总量）====
node test_decompose.js --audit --brief
echo.
echo ==== 3/7 一体化体检 ====
node test_health.js
echo.
echo ==== 4/7 权威优先级（预置表/数据层）====
node test_authority.js
echo.
echo ==== 5/7 查词辅助（纠错/词形还原）====
node test_lookup.js
echo.
echo ==== 6/7 词根增强单元测试 ====
node tests/enhancements.test.js
echo.
echo ==== 7/7 morph 构建脚本单元测试 ====
python -m unittest discover -s tests -p "test_*.py"
echo.
echo 全部跑完。按任意键关闭。
pause >nul
