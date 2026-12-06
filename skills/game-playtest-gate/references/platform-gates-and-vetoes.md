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
