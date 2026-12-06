# 玩法不变量与真实输入

采样默认不依赖浏览器。需要网页真跑时，才用仓库里的可选驱动，不要把 Node 写成打分前置条件。

## 七条不变量

1. 计分只在真实得分动作之后变化。
2. 长时间无操作应当失败，而不是自动胜利。
3. 结算按钮有可见文字。
4. `render_game_to_text()` 返回合法 JSON，至少含 `coords`、`mode`、`scene`、`score`、`player`、`entities`、`warnings`。
5. 设计好的压迫在受伤前有预兆。
6. 实体交互若伤害不对称且没有设计说明，记 `QA FLAG`，先审计再改数值。
7. 静音切换可达，通常是 `m`。

## 只读红线

- 只发真实键鼠或触屏。动作序列使用 `buttons`、`frames`、`mouse_x`、`mouse_y`。
- 可以读 `render_game_to_text()` 和 `window.__PLAYTEST_TELEMETRY__`。
- 不可以改血、开无敌、跳关、直接调用结算。
- 截图落在 `shots/<run_id>_t<sec>.png`。动态遮罩只盖计时器一类无关变化，不盖被测主体。
- 浏览器和录屏进程必须在结束路径里关闭。

`page.clock` 仅限 Layer ① 确定性回归单测，严禁用于 L1/L2 真实性能与手感采样轮。手感轮用真实等待和真实帧时间。

三引擎探针在 `examples/`。它们只导出 JSONL 行和只读快照。Phaser 文件可在 Node 里导入；Godot 4 与 Unity 文件接入前先在空场景导出 1 局。
