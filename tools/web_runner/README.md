# 可选 Web 真跑套件

Python 版 `playtest_eval` CLI 可以完全脱离 Node 与 Playwright 独立打分、合并、过门槛和出报告。不需要浏览器时，不要安装本目录。

`web_runner` 只是可选增强：

- `playtest_driver.mjs` 吸收动作序列 JSON（`steps[].buttons` / `frames` / `mouse_x` / `mouse_y`）、移动端视口与触控，以及动态遮罩截图。它只发送真实键鼠或触屏，只读采集 `render_game_to_text()` 与 `window.__PLAYTEST_TELEMETRY__`，监听 `console.error` 与 `pageerror`。`try/finally` 会关掉浏览器和录屏进程。产物是 `runs.jsonl` 与 `shots/<run_id>_t<sec>.png`。
- `invariants_template.spec.mjs` 给出 7 条玩法不变量模板：计分、无操作必败、结算按钮可见文字、`render_game_to_text()` 合法、设计意图压迫、实体交互不对称的 `QA FLAG`、静音切换。

`page.clock` 仅限 Layer ① 确定性回归单测，严禁用于 L1/L2 真实性能与手感采样轮。

在仓库根目录、并且已经安装 Playwright 时：

```bash
node tools/web_runner/playtest_driver.mjs --actions-file templates/actions-sequence.example.json --out-dir output/playtest
node --check tools/web_runner/playtest_driver.mjs
node --check tools/web_runner/invariants_template.spec.mjs
```

移动端视口加 `--mobile`。遮罩选择器可重复 `--mask`。外部录屏命令用 `--record-cmd`，无论成功失败都会在 `finally` 里结束。
