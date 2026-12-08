using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using UnityEngine;

/// <summary>
/// Honest boundary: schema matches the Phaser adapter verified under Node.
/// Written to the Unity C# API and not compiled inside an editor.
/// Before wiring, export one JSONL row from an empty scene.
/// Observations are copied. There is no health edit, invincibility, stage skip, or direct settlement.
/// </summary>
public class PlaytestTelemetry : MonoBehaviour
{
    public string coords = "world";
    public string mode = "boot";
    public string scene = "boot";
    public int score;
    public string buildId = "dev";
    public string persona = "mid";

    readonly List<float> frames = new List<float>();
    readonly List<string> events = new List<string>();
    readonly List<string> warnings = new List<string>();
    readonly List<string> enemyKills = new List<string>();
    readonly List<string> waveSummaries = new List<string>();
    readonly List<string> hitfeelEvents = new List<string>();
    string runId = "";
    string playerJson = "{\"x\":0,\"y\":0,\"hp\":null}";
    string entitiesJson = "[]";
    int errors;
    bool hasAudio;
    object seedValue;
    int? parserStates;
    int? rendererStates;

    public void Setup(string nextBuildId, string nextPersona, object seed)
    {
        buildId = nextBuildId ?? buildId;
        persona = nextPersona ?? persona;
        seedValue = seed;
    }

    public void BeginRun(string nextRunId)
    {
        runId = nextRunId ?? "";
        mode = "playing";
        frames.Clear();
        events.Clear();
        enemyKills.Clear();
        waveSummaries.Clear();
        hitfeelEvents.Clear();
        errors = 0;
        parserStates = null;
        rendererStates = null;
    }

    public void RecordParserRenderer(int parserCount, int rendererCount)
    {
        parserStates = parserCount;
        rendererStates = rendererCount;
    }

    public void RecordFrameMs(float ms)
    {
        if (ms > 0f) frames.Add(ms);
    }

    public void RecordFirstEvent(string eventName, float timeS, string sceneId, string category)
    {
        if (!string.IsNullOrEmpty(sceneId)) scene = sceneId;
        events.Add(string.Format(
            CultureInfo.InvariantCulture,
            "{{\"name\":{0},\"time_s\":{1},\"scene\":{2},\"category\":{3}}}",
            Json(eventName),
            timeS.ToString("0.###", CultureInfo.InvariantCulture),
            Json(sceneId ?? scene),
            Json(category ?? "")));
    }

    public void RecordError(string message)
    {
        errors += 1;
        warnings.Add(message ?? "error");
    }

    // Schema-aligned with record_enemy_kill / record_wave_summary / record_hitfeel_event
    public void RecordEnemyKill(string enemyTier, float hitsToKill, float ttkS, bool weakpoint = false, int upgradeTier = 0)
    {
        enemyKills.Add(string.Format(
            CultureInfo.InvariantCulture,
            "{{\"tier\":{0},\"hits_to_kill\":{1},\"ttk_s\":{2},\"weakpoint\":{3},\"upgrade_tier\":{4}}}",
            Json(enemyTier ?? "fodder"),
            hitsToKill.ToString("0.###", CultureInfo.InvariantCulture),
            ttkS.ToString("0.###", CultureInfo.InvariantCulture),
            weakpoint ? "true" : "false",
            upgradeTier.ToString(CultureInfo.InvariantCulture)));
    }

    public void RecordWaveSummary(int waveIndex, bool cleared, float damageTaken, int killCount, float durationS, float reliefS = 0f, float intensity = 0f)
    {
        var extra = intensity > 0f
            ? ",\"intensity\":" + intensity.ToString("0.###", CultureInfo.InvariantCulture)
            : "";
        waveSummaries.Add(string.Format(
            CultureInfo.InvariantCulture,
            "{{\"wave\":{0},\"cleared\":{1},\"damage_taken\":{2},\"kill_count\":{3},\"duration_s\":{4},\"relief_s\":{5}{6}}}",
            waveIndex.ToString(CultureInfo.InvariantCulture),
            cleared ? "true" : "false",
            damageTaken.ToString("0.###", CultureInfo.InvariantCulture),
            killCount.ToString(CultureInfo.InvariantCulture),
            durationS.ToString("0.###", CultureInfo.InvariantCulture),
            reliefS.ToString("0.###", CultureInfo.InvariantCulture),
            extra));
    }

    public void RecordHitfeelEvent(string hitTier, float hitstopMs, float timeS = 0f)
    {
        hitfeelEvents.Add(string.Format(
            CultureInfo.InvariantCulture,
            "{{\"tier\":{0},\"hitstop_ms\":{1},\"time_s\":{2}}}",
            Json(hitTier ?? "light"),
            hitstopMs.ToString("0.###", CultureInfo.InvariantCulture),
            timeS.ToString("0.###", CultureInfo.InvariantCulture)));
    }

    public void Observe(string nextMode, string nextScene, int nextScore, string nextPlayerJson, string nextEntitiesJson)
    {
        if (!string.IsNullOrEmpty(nextMode)) mode = nextMode;
        if (!string.IsNullOrEmpty(nextScene)) scene = nextScene;
        score = nextScore;
        if (!string.IsNullOrEmpty(nextPlayerJson)) playerJson = nextPlayerJson;
        if (!string.IsNullOrEmpty(nextEntitiesJson)) entitiesJson = nextEntitiesJson;
    }

    public string RenderGameToText()
    {
        var builder = new StringBuilder();
        builder.Append("{\"readonly\":true");
        Append(builder, "coords", Json(coords));
        Append(builder, "mode", Json(mode));
        Append(builder, "scene", Json(scene));
        Append(builder, "score", score.ToString(CultureInfo.InvariantCulture));
        AppendRaw(builder, "player", string.IsNullOrEmpty(playerJson) ? "null" : playerJson);
        AppendRaw(builder, "entities", string.IsNullOrEmpty(entitiesJson) ? "[]" : entitiesJson);
        builder.Append(",\"warnings\":[");
        for (var i = 0; i < warnings.Count; i++)
        {
            if (i > 0) builder.Append(',');
            builder.Append(Json(warnings[i]));
        }
        builder.Append("]}");
        return builder.ToString();
    }

    public string EndRun(string outcome)
    {
        var label = outcome ?? "unknown";
        var won = IsWin(label);
        float sum = 0f;
        for (var i = 0; i < frames.Count; i++) sum += frames[i];
        var mean = frames.Count > 0 ? sum / frames.Count : 0f;
        var fps = mean > 0f ? (1000f / mean).ToString("0.###", CultureInfo.InvariantCulture) : "null";
        var duration = frames.Count > 0
            ? (sum / 1000f).ToString("0.###", CultureInfo.InvariantCulture)
            : "0";
        var builder = new StringBuilder();
        builder.Append('{');
        builder.Append("\"run_id\":").Append(Json(runId));
        Append(builder, "persona", Json(persona));
        Append(builder, "build_id", Json(buildId));
        AppendRaw(builder, "seed", seedValue == null ? "null" : Json(Convert.ToString(seedValue, CultureInfo.InvariantCulture)));
        Append(builder, "outcome", Json(label));
        AppendRaw(builder, "won", won ? "true" : "false");
        AppendRaw(builder, "fps_avg", fps);
        AppendRaw(builder, "frame_time_p95_ms", PercentileJson(frames, 95f));
        AppendRaw(builder, "duration_s", duration);
        AppendRaw(builder, "error_count", errors.ToString(CultureInfo.InvariantCulture));
        AppendRaw(builder, "has_audio", hasAudio ? "true" : "false");
        builder.Append(",\"first_events\":[");
        for (var i = 0; i < events.Count; i++)
        {
            if (i > 0) builder.Append(',');
            builder.Append(events[i]);
        }
        builder.Append("]");
        AppendRaw(builder, "render_game_to_text", "{\"readonly\":true,\"summary\":" + Json(RenderGameToText()) + "}");
        AppendRaw(builder, "invariants", "{\"parser_matches_renderer\":" + ParserMatchesJson() + "}");
        if (enemyKills.Count > 0 || waveSummaries.Count > 0 || hitfeelEvents.Count > 0)
        {
            var ct = new StringBuilder();
            ct.Append("{\"enemy_kills\":[");
            for (var i = 0; i < enemyKills.Count; i++) { if (i > 0) ct.Append(','); ct.Append(enemyKills[i]); }
            ct.Append("],\"wave_summaries\":[");
            for (var i = 0; i < waveSummaries.Count; i++) { if (i > 0) ct.Append(','); ct.Append(waveSummaries[i]); }
            ct.Append("],\"hitfeel_events\":[");
            for (var i = 0; i < hitfeelEvents.Count; i++) { if (i > 0) ct.Append(','); ct.Append(hitfeelEvents[i]); }
            ct.Append("]}");
            AppendRaw(builder, "combat_telemetry", ct.ToString());
        }
        builder.Append('}');
        mode = "result";
        return builder.ToString();
    }

    static bool IsWin(string label)
    {
        switch ((label ?? "").ToLowerInvariant())
        {
            case "win":
            case "won":
            case "victory":
            case "clear":
            case "cleared":
            case "pass":
            case "success":
                return true;
            default:
                return false;
        }
    }

    static void Append(StringBuilder builder, string key, string quoted)
    {
        builder.Append(",\"").Append(key).Append("\":").Append(quoted);
    }

    static void AppendRaw(StringBuilder builder, string key, string raw)
    {
        builder.Append(",\"").Append(key).Append("\":").Append(raw);
    }

    string ParserMatchesJson()
    {
        if (parserStates == null || rendererStates == null) return "null";
        return parserStates.Value == rendererStates.Value ? "true" : "false";
    }

    static string PercentileJson(List<float> values, float percentile)
    {
        if (values.Count == 0) return "null";
        var sorted = new List<float>(values);
        sorted.Sort();
        var rank = (percentile / 100f) * (sorted.Count - 1);
        var lo = (int)Math.Floor(rank);
        var hi = (int)Math.Ceiling(rank);
        var value = lo == hi ? sorted[lo] : sorted[lo] + (rank - lo) * (sorted[hi] - sorted[lo]);
        return value.ToString("0.###", CultureInfo.InvariantCulture);
    }

    static string Json(string value)
    {
        if (value == null) return "null";
        var builder = new StringBuilder(value.Length + 2);
        builder.Append('"');
        foreach (var ch in value)
        {
            switch (ch)
            {
                case '\\':
                    builder.Append("\\\\");
                    break;
                case '"':
                    builder.Append("\\\"");
                    break;
                case '\n':
                    builder.Append("\\n");
                    break;
                case '\r':
                    builder.Append("\\r");
                    break;
                case '\t':
                    builder.Append("\\t");
                    break;
                case '\b':
                    builder.Append("\\b");
                    break;
                case '\f':
                    builder.Append("\\f");
                    break;
                default:
                    if (ch < 0x20)
                    {
                        builder.Append("\\u");
                        builder.Append(((int)ch).ToString("x4", CultureInfo.InvariantCulture));
                    }
                    else
                    {
                        builder.Append(ch);
                    }
                    break;
            }
        }
        builder.Append('"');
        return builder.ToString();
    }
}
