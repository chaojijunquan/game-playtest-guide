# 平台门禁与否决

总状态只看五态。优先级：`fail` > `untested` > `pass`。`warning` 与 `not_applicable` 不把 pass 拉低。阻断原因只收录 fail 与 untested。

## 分数线

七档都查加权、D11A、适用的子锚点、D3、玩法组（微信上架档不单设玩法组线）、全维底线、D12、D2。internal 不做逐维目标。其余平台用 `max(全维底线, 该维目标)`。

核心维未测单独阻断。活跃且 `evidence_status=confirmed` 的 P0，或同样已确认且 `blocking=true` 的 B，直接失败。

正常负载报错必须是 0。

## 通用否决

这些项在多数平台都要有明确的 true/false，不能留空：

- `error_or_crash`
- `lookalike_majority`
- `ai_watermark_or_garbled_text`
- `d11a_below_floor_or_core_untested`
- `active_p0_or_blocking_bug`

`chinese_only_ui` 用于 Poki、iOS 和 Steam。微信两档不查这一项。

internal 缺否决记录只警告。Poki、iOS、微信、Steam 的适用项缺记录是 untested，不放行。

平台专用否决见同目录的 Steam 说明与 Poki / iOS / 微信清单。配置以 `configs/` 里的八份 `art-first*.yaml` 为准。

## 视频动态与打击感红线映射（可选 `--video`）

不传 `--video` 且 `merged.json` 不含 `video_eval` 时，七档门禁与 G1–G6 行为 100% 不变。传入 `--video <video-score.json>` 或 `merged.json` 已挂载 `video_eval` 时：

- **直接阻断（`fail`）**：视频红线草稿中标记阻断的 `P0`/`B` 自动合并入 `active_p0_or_blocking_bug` 与对应否决项：
  - `VF-WCAG-FLASH (P0)`：1 秒滑窗闪光 > 3 次（违反 WCAG 2.3.1 光敏安全）。
  - `VF-INPUT-DROP (P0)`：联查确认输入吞键。
  - `VF-SLOWMO-LEAK (P0)`：切场景残留慢动作/卡死。
  - `VF-FREEZE-BLACK (B)`：严重连续冻帧 ≥ 500ms 或黑屏占比 > 2%（`D12` 技术故障）。
- **非阻断告警 / 整改项（`P1`/`P2`）**：顿帧超 120ms/300ms/s、过曝 > 35%、音频削波 > 1%、声画偏差 > 1 帧、缺少减震/减闪设置证据，写入报告与任务卡并按维度桥接 `game-hit-feel-brief` / `game-hit-feel-add` 或 `game-ui-eval`。
- **防误杀与封顶复核**：`card-rpg` / `management` / `puzzle` 豁免 `action` 的 `A4` 40% 静态面积 3.0 封顶；无论视频 E1–E8 独立分卡多高（AI 最高 4.5），回填 `D3` 时未真人校准仍严守 Bot `4.0` 硬封顶。
