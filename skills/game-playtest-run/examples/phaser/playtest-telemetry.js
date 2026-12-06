/**
 * Honest boundary: this Phaser adapter's schema is verified by a real Node run.
 * Godot 4 and Unity C# siblings are written to official APIs and were not compiled
 * in an editor; before wiring, export one JSONL row from an empty scene.
 * This module only copies observations. It has no health edit, invincibility,
 * stage skip, or direct settlement call.
 */

function num(value) {
  if (typeof value === "boolean" || value === null || value === undefined) return null;
  if (typeof value === "string" && value.trim() === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function copyPlayer(raw) {
  const src = raw && typeof raw === "object" ? raw : {};
  return {
    x: num(src.x) ?? 0,
    y: num(src.y) ?? 0,
    hp: num(src.hp),
  };
}

function copyEntities(raw) {
  if (!Array.isArray(raw)) return [];
  return raw.map((item) => {
    const src = item && typeof item === "object" ? item : {};
    return {
      id: String(src.id ?? ""),
      kind: String(src.kind ?? "entity"),
      x: num(src.x) ?? 0,
      y: num(src.y) ?? 0,
      hp: num(src.hp),
    };
  });
}

export class PlaytestTelemetry {
  constructor(options = {}) {
    this.buildId = String(options.buildId ?? "dev");
    this.persona = String(options.persona ?? "mid");
    this.seed = options.seed ?? null;
    this.coords = "world";
    this.mode = "boot";
    this.scene = "boot";
    this.score = 0;
    this.player = { x: 0, y: 0, hp: null };
    this.entities = [];
    this.warnings = [];
    this._runId = null;
    this._frames = [];
    this._events = [];
    this._errors = 0;
    this._audio = false;
    this._parserStates = null;
    this._rendererStates = null;
  }

  beginRun(runId) {
    this._runId = String(runId);
    this.mode = "playing";
    this._frames = [];
    this._events = [];
    this._errors = 0;
    this._parserStates = null;
    this._rendererStates = null;
    return this._runId;
  }

  recordFrameMs(ms) {
    const value = num(ms);
    if (value !== null && value > 0) this._frames.push(value);
  }

  recordFirstEvent(name, timeS, sceneName, category) {
    const event = {
      name: String(name),
      time_s: num(timeS),
      scene: sceneName ? String(sceneName) : this.scene,
      category: category ? String(category) : "",
    };
    this._events.push(event);
    if (sceneName) this.scene = String(sceneName);
    return event;
  }

  recordError(message) {
    this._errors += 1;
    this.warnings.push(String(message ?? "error"));
  }

  observe(snapshot) {
    const src = snapshot && typeof snapshot === "object" ? snapshot : {};
    if (src.coords) this.coords = String(src.coords);
    if (src.mode) this.mode = String(src.mode);
    if (src.scene) this.scene = String(src.scene);
    if (num(src.score) !== null) this.score = num(src.score);
    if (src.player) this.player = copyPlayer(src.player);
    if (src.entities) this.entities = copyEntities(src.entities);
    if (Array.isArray(src.warnings)) this.warnings = src.warnings.map((item) => String(item));
    if (typeof src.has_audio === "boolean") this._audio = src.has_audio;
    if (Object.prototype.hasOwnProperty.call(src, "parser_state_count")) {
      this._parserStates = num(src.parser_state_count);
    }
    if (Object.prototype.hasOwnProperty.call(src, "renderer_state_count")) {
      this._rendererStates = num(src.renderer_state_count);
    }
  }

  recordParserRenderer(parserCount, rendererCount) {
    this._parserStates = num(parserCount);
    this._rendererStates = num(rendererCount);
  }

  _parserMatchesRenderer() {
    if (this._parserStates === null || this._rendererStates === null) return null;
    return this._parserStates === this._rendererStates;
  }

  renderGameToText() {
    return JSON.stringify({
      readonly: true,
      coords: this.coords,
      mode: this.mode,
      scene: this.scene,
      score: this.score,
      player: this.player,
      entities: this.entities,
      warnings: this.warnings,
    });
  }

  _percentile(sorted, p) {
    if (!sorted.length) return null;
    const rank = (p / 100) * (sorted.length - 1);
    const lo = Math.floor(rank);
    const hi = Math.ceil(rank);
    if (lo === hi) return sorted[lo];
    return sorted[lo] + (rank - lo) * (sorted[hi] - sorted[lo]);
  }

  endRun(outcome) {
    const label = String(outcome ?? "unknown");
    const won = ["win", "won", "victory", "clear", "cleared", "pass", "success"].includes(label.toLowerCase());
    const frames = this._frames.slice().sort((a, b) => a - b);
    const mean = frames.length ? frames.reduce((sum, item) => sum + item, 0) / frames.length : null;
    const first = this._events.find((item) => {
      const blob = `${item.category} ${item.name}`.toLowerCase();
      return blob.includes("success") || blob.includes("first_hit") || blob.includes("score");
    });
    const row = {
      run_id: this._runId,
      persona: this.persona,
      build_id: this.buildId,
      seed: this.seed,
      outcome: label,
      won,
      fps_avg: mean ? 1000 / mean : null,
      frame_time_p95_ms: this._percentile(frames, 95),
      duration_s: frames.length ? frames.reduce((sum, item) => sum + item, 0) / 1000 : 0,
      first_success_s: first ? first.time_s : null,
      first_events: this._events,
      error_count: this._errors,
      has_audio: this._audio,
      render_game_to_text: {
        readonly: true,
        summary: this.renderGameToText(),
      },
      invariants: { parser_matches_renderer: this._parserMatchesRenderer() },
    };
    this.mode = won ? "result" : "result";
    return JSON.stringify(row);
  }
}
