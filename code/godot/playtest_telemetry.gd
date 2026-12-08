extends Node
class_name PlaytestTelemetry
## Honest boundary: schema matches the Phaser adapter verified under Node.
## This Godot 4 script follows official APIs and was not compiled in an editor.
## Before wiring, export one JSONL row from an empty scene.
## Observations are copied here. There is no health edit, invincibility, stage skip, or direct settlement.

var coords := "world"
var mode := "boot"
var scene_name := "boot"
var score := 0
var player := {"x": 0.0, "y": 0.0, "hp": null}
var entities: Array = []
var warnings: Array = []
var build_id := "dev"
var persona := "mid"
var seed_value = null
var _run_id := ""
var _frames: Array = []
var _events: Array = []
var _errors := 0
var _audio := false
var _parser_states = null
var _renderer_states = null
var _enemy_kills: Array = []
var _wave_summaries: Array = []
var _hitfeel_events: Array = []


func setup(options: Dictionary) -> void:
	build_id = str(options.get("build_id", build_id))
	persona = str(options.get("persona", persona))
	if options.has("seed"):
		seed_value = options["seed"]


func begin_run(run_id: String) -> void:
	_run_id = run_id
	mode = "playing"
	_frames = []
	_events = []
	_errors = 0
	_parser_states = null
	_renderer_states = null
	_enemy_kills = []
	_wave_summaries = []
	_hitfeel_events = []


func record_frame_ms(ms: float) -> void:
	if ms > 0.0:
		_frames.append(ms)


func record_first_event(event_name: String, time_s: float, scene_id: String, category: String) -> void:
	_events.append({
		"name": event_name,
		"time_s": time_s,
		"scene": scene_id,
		"category": category,
	})
	if scene_id != "":
		scene_name = scene_id


func record_error(message: String) -> void:
	_errors += 1
	warnings.append(message)


func record_enemy_kill(enemy_tier: String, hits_to_kill: float, ttk_s: float, weakpoint: bool = false, upgrade_tier: int = 0) -> void:
	_enemy_kills.append({
		"tier": enemy_tier,
		"hits_to_kill": hits_to_kill,
		"ttk_s": ttk_s,
		"weakpoint": weakpoint,
		"upgrade_tier": upgrade_tier,
	})


func record_wave_summary(wave_index: int, cleared: bool, damage_taken: float, kill_count: int, duration_s: float, relief_s: float = 0.0, intensity: float = 0.0) -> void:
	var item := {
		"wave": wave_index,
		"cleared": cleared,
		"damage_taken": damage_taken,
		"kill_count": kill_count,
		"duration_s": duration_s,
		"relief_s": relief_s,
	}
	if intensity > 0.0:
		item["intensity"] = intensity
	_wave_summaries.append(item)


func record_hitfeel_event(hit_tier: String, hitstop_ms: float, time_s: float = 0.0) -> void:
	_hitfeel_events.append({
		"tier": hit_tier,
		"hitstop_ms": hitstop_ms,
		"time_s": time_s,
	})


func observe(snapshot: Dictionary) -> void:
	if snapshot.has("coords"):
		coords = str(snapshot["coords"])
	if snapshot.has("mode"):
		mode = str(snapshot["mode"])
	if snapshot.has("scene"):
		scene_name = str(snapshot["scene"])
	if snapshot.has("score"):
		score = int(snapshot["score"])
	if snapshot.has("player") and snapshot["player"] is Dictionary:
		player = (snapshot["player"] as Dictionary).duplicate(true)
	if snapshot.has("entities") and snapshot["entities"] is Array:
		entities = (snapshot["entities"] as Array).duplicate(true)
	if snapshot.has("warnings") and snapshot["warnings"] is Array:
		warnings = (snapshot["warnings"] as Array).duplicate(true)
	if snapshot.has("has_audio"):
		_audio = bool(snapshot["has_audio"])


func render_game_to_text() -> String:
	var snap := {
		"readonly": true,
		"coords": coords,
		"mode": mode,
		"scene": scene_name,
		"score": score,
		"player": player,
		"entities": entities,
		"warnings": warnings,
	}
	return JSON.stringify(snap)


func record_parser_renderer(parser_count: int, renderer_count: int) -> void:
	_parser_states = parser_count
	_renderer_states = renderer_count


func _parser_matches_renderer():
	if _parser_states == null or _renderer_states == null:
		return null
	return int(_parser_states) == int(_renderer_states)


func _percentile(values: Array, p: float):
	if values.is_empty():
		return null
	var sorted := values.duplicate()
	sorted.sort()
	var rank := (p / 100.0) * float(sorted.size() - 1)
	var lo := int(floor(rank))
	var hi := int(ceil(rank))
	if lo == hi:
		return float(sorted[lo])
	return float(sorted[lo]) + (rank - float(lo)) * (float(sorted[hi]) - float(sorted[lo]))


func _mean(values: Array) -> float:
	if values.is_empty():
		return 0.0
	var total := 0.0
	for value in values:
		total += float(value)
	return total / float(values.size())


func end_run(outcome: String) -> String:
	var won := outcome.to_lower() in ["win", "won", "victory", "clear", "cleared", "pass", "success"]
	var mean_ms := _mean(_frames)
	var first_s = null
	for event in _events:
		var blob := str(event.get("category", "")) + " " + str(event.get("name", ""))
		var low := blob.to_lower()
		if low.find("success") >= 0 or low.find("first_hit") >= 0 or low.find("score") >= 0:
			first_s = event.get("time_s")
			break
	var row := {
		"run_id": _run_id,
		"persona": persona,
		"build_id": build_id,
		"seed": seed_value,
		"outcome": outcome,
		"won": won,
		"fps_avg": (1000.0 / mean_ms) if mean_ms > 0.0 else null,
		"frame_time_p95_ms": _percentile(_frames, 95.0),
		"duration_s": (_mean(_frames) * float(_frames.size())) / 1000.0 if not _frames.is_empty() else 0.0,
		"first_success_s": first_s,
		"first_events": _events,
		"error_count": _errors,
		"has_audio": _audio,
		"render_game_to_text": {
			"readonly": true,
			"summary": render_game_to_text(),
		},
		"invariants": {"parser_matches_renderer": _parser_matches_renderer()},
	}
	if not _enemy_kills.is_empty() or not _wave_summaries.is_empty() or not _hitfeel_events.is_empty():
		row["combat_telemetry"] = {
			"enemy_kills": _enemy_kills,
			"wave_summaries": _wave_summaries,
			"hitfeel_events": _hitfeel_events,
		}
	mode = "result"
	return JSON.stringify(row)
