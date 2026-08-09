# 离线网页报告

网页报告由 `scripts/generate_report.py` 生成，不引入 CDN、浏览器网络请求或第三方前端依赖。报告模板位于 `assets/report_template.html`，生成器只负责排盘数据、规则关系和 JSON 注入，页面渲染由模板完成。

## 生成

```bash
python3 scripts/generate_report.py 1990-05-15T14:30:00 \
  --longitude 116.4 --sex 男 --output reports/1990.html
```

完整批命使用 `--analysis-json` 提供已经完成的 v2.0 或 v2.1 分析。JSON 必须符合
`knowledge/report_contract.json`：包含完整章节、逐条流派、置信度、证据、反馈隔离和
定性结构事实。AI 不提交任何走势图数值，四维分由生成器计算。

v2.1 可在既有 claim 上增加 `title/why/age_windows/focus/mechanism/citations`。这些字段
只丰富正文，不参与走势图计算；页面按 `method` 将结论分为子平、真宗子平、盲派三栏，
某栏无结论时保持空栏提示。`citations` 只引用本地 `knowledge/` 下实际存在的 JSON、TXT
或 Markdown，每条 claim 最多 3 段、每段不超过 120 字。`focus` 或 `age_windows` 在任何
章节出现时都必须有非空 evidence。

## 页面数据

- 命盘总览：`chart.py` 的四柱、策略、警告、旬空
- 十神藏干：`chart.py.details`
- 五行分布：按天干计 1、藏干计 0.5 的结构统计，仅作可视化
- 大运：`chart.py.dayun` 的方向、起运年龄和大运柱
- 完整批命正文：v2 JSON 的命格、外貌、家庭、性格、事业、财富、婚姻、健康、六亲、大运、流年和建议；v2.1 额外展示原因、年龄窗口和本地语料短引文
- 九阶段：`knowledge/life_stages.json` 模板与 v2 阶段结论合并，不能把模板直接当作命定事件
- 核对清单：`knowledge/verification_hooks.json` 的 A/B/C/D 档
- 年度关系：离线规则引擎生成，默认年份范围为出生年后 90 年

## 引导问答

九阶段采用两层展示：`analysis.life_stages` 中有依据的 verdict、method、confidence 和
evidence 作为“本命分析结论”置顶；`knowledge/life_stages.json` 的九段主题、限运和
event_types 始终作为“通用阶段核对框架 · 非本命断语”展示。模板事件只生成中性问题，
不写成已经发生或未来必然发生的事实，也不把原始 X/XXXX 断语模板带入网页。

核对清单同时保留两层：`analysis.verification` 是本命待核对结论；
`verification_hooks.json` 的 A/B/C/D 26 个钩子是通用问题。基础理解问题固定读取同文件
的 `common_questions` 15 项，不在 HTML 中硬编码。C 档应期窗口与证伪点只由 hook 的
`evidence.basis` 和 `verification` 机械组合，不另造断语。

“继续问 Claude”工作台包含基础理解、九阶段、验证清单和案例启发四组问题。用户可复制
单题、加入可编辑模板或复制完整模板；静态网页不会自动发送任何内容。Clipboard API 在
`file://` 下不可用时回退到本地 textarea 复制。完整模板只包含报告已有出生资料、四柱、
摘要和纪律说明，不留 X、XXXX 或模板标记；用户自行粘贴到 Claude 后继续使用本 Skill，
仍须离线使用知识库并保持预测与反馈分离。

案例启发只读取本地 gitignored `database/cases_normalized.json` 的四柱结构、method 和
claim topic，在内存中按同日干、同月支、同日支选题并归入固定匿名类别。页面不包含 case
id、原始四柱、raw_record、断语、反馈或事件年份；至少两个候选案例支持的类别才显示，且
统一标为 `case_derived`。案例问题不进入 claim、confidence、四维规则或走势图。

## K 线口径

基础报告指标是 `activity_index`。完整 v2 报告改用财富、事业、感情、健康四维
`life_domain_activity`，综合权重固定为 30%/25%/20%/25%。每条规则保留
`id/effect/detail/target/method/evidence`，并可切换查看综合 K 线与四条领域分线。

所有指标表示传统命理领域关系活跃度，不表示吉凶、成功率、收益或疾病风险。

没有命中规则时收盘值保持 20，规则列表为空，并显示“未发现当前规则集定义的强关系”。

## 网页版提问表

Markdown 提问表（`intake/*.md`）可另生成可保存、可离线填写、单文件导出的网页版，
方便客户在浏览器中点击勾选、输入反馈。网页版与 Markdown 版共用同一批 row 生成函数，
`generate_case_intake.py --format html` 只负责把已生成的 row 打包成 JSON 注入
`assets/intake_template.html` 的 `const I=__INTAKE_JSON__` 占位符，页面渲染由模板完成。

```bash
python3 scripts/generate_case_intake.py --analysis-json reports/analysis_1990-05-15.json \
  --mode full --format html --output intake/1990-05-15-full.html
python3 scripts/generate_case_intake.py --analysis-json reports/analysis_1990-05-15.json \
  --mode compact --format html --output intake/1990-05-15-compact.html
```

页面功能（原生 JS，无 CDN / 无网络请求）：

- 出生资料逐项渲染为可编辑输入框，预填 `value`，客户直接改正；自动保存到
  `localStorage`（key = `intake:<case_id>:<mode>`），刷新不丢，可点“清空已填”。
- 每条核对行渲染断语文本 + 反馈 `<textarea>` + 是/否/不确定 三个互斥勾选按钮
  （`data-opt`）；`natal` 行加“本命结论”标记。C 档未来应期、九阶段通用问题等
  非本命断语保持中性问题句式，不把 X/XXXX 模板带入页面。
- “复制填写结果”把当前输入组装成与 Markdown 提问表完全一致的表格文本
  （`navigator.clipboard` 不可用时回退 textarea 全选）；另可“下载 .md”保存同名文件。
  勾选格式固定 `是 [x]　否 [ ]　不确定 [ ]`（全角空格分隔），与
  `archive_case_intake.py --filled-md` 的解析器逐字节兼容。
- 底部保留统一免责声明与回传提示。

**归档闭环**：客户在网页版填写 →「复制填写结果」粘贴回传 → 与 md 版同链路：
`py scripts/archive_case_intake.py --filled-md intake/<date>.md` 解析 DRAFT →
整理 record → 归档 `database/cases_user.json`。`parse_filled_md()` 对网页导出文本
无需任何改动。

## 约束

- 年/月/大运边界沿用 `chart.py` 的民用时口径；日/时在提供经度时采用真太阳时。
- 报告是静态 HTML，可断网打开。
- 原始案例不参与网页分值的隐式训练；案例只能作为显式证据引用。
- 生病、财务和未来趋势内容必须保留现有免责声明。
- 网页版提问表导出结果与 Markdown 版格式一致，同样遵守预测与反馈分离：反馈只作
  案例记录，绝不反向改写已给出的断语。
