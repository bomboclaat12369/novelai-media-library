using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace NovelAI.MediaSuite;

internal sealed record ActivatedLore(string Id, string Name, string Text);

internal static class WritingContext
{
    private static string Str(JsonElement e, string key) => e.TryGetProperty(key, out var v) ? v.GetString() ?? "" : "";
    private static bool Flag(JsonElement e, string key, bool fallback = false) => e.TryGetProperty(key, out var v) ? v.GetBoolean() : fallback;

    internal static int CheckBook(string json)
    {
        using var d = JsonDocument.Parse(json);
        if (!d.RootElement.TryGetProperty("entries", out var entries) || entries.ValueKind != JsonValueKind.Array)
            throw new ArgumentException("Choose an exported NovelAI .lorebook file.");
        foreach (var entry in entries.EnumerateArray())
        {
            if (!entry.TryGetProperty("text", out var text) || text.ValueKind != JsonValueKind.String
                || !entry.TryGetProperty("keys", out var keys) || keys.ValueKind != JsonValueKind.Array
                || keys.EnumerateArray().Any(k => k.ValueKind != JsonValueKind.String))
                throw new ArgumentException("This lorebook entry is missing text or activation keys.");
            if (entry.TryGetProperty("advancedConditions", out var rules) && rules.GetArrayLength() != 0)
                throw new ArgumentException("This lorebook uses advanced conditions. Export the entries with standard activation keys for this version.");
        }
        return entries.GetArrayLength();
    }
    private static bool Match(string key, string input)
    {
        if (string.IsNullOrWhiteSpace(key)) return false;
        string pattern;
        var options = RegexOptions.CultureInvariant;
        var end = key.LastIndexOf('/');
        if (key.StartsWith('/') && end > 0)
        {
            pattern = key[1..end];
            foreach (var flag in key[(end+1)..])
                options |= flag switch {'i'=>RegexOptions.IgnoreCase,'s'=>RegexOptions.Singleline,'m'=>RegexOptions.Multiline,'u'=>RegexOptions.None,
                    _=>throw new ArgumentException("An entry uses an unsupported regex flag.")};
        }
        else
        {
            if (key.Contains(" & ")) return key.Split(" & ").All(part => Match(part.Trim(), input));
            pattern = (char.IsLetterOrDigit(key[0]) ? @"(?<![\p{L}\p{N}_])" : "") + Regex.Escape(key) +
                (char.IsLetterOrDigit(key[^1]) ? @"(?![\p{L}\p{N}_])" : "");
            options |= RegexOptions.IgnoreCase;
        }
        return Regex.IsMatch(input, pattern, options, TimeSpan.FromMilliseconds(100));
    }
    internal static List<ActivatedLore> Activate(string book, string context, string direction, string memory, string note)
    {
        var active = new List<ActivatedLore>();
        if (book.Length == 0) return active;
        using var doc = JsonDocument.Parse(book);
        var root = doc.RootElement;
        var off = root.TryGetProperty("categories", out var cats) ? cats.EnumerateArray().Where(c => !Flag(c, "enabled", true))
            .Select(c => Str(c,"id")).ToHashSet() : new HashSet<string>();
        var candidates = root.GetProperty("entries").EnumerateArray().Where(e => Flag(e,"enabled",true) && !off.Contains(Str(e,"category"))).ToList();
        bool added;
        do
        {
            added = false;
            foreach (var entry in candidates.ToArray())
            {
                int range = entry.TryGetProperty("searchRange", out var r) ? r.GetInt32() : 1000;
                int length = Math.Clamp(range, 0, context.Length);
                string search = context[(context.Length-length)..] + "\n" + direction;
                if (Flag(entry,"nonStoryActivatable"))
                    search += "\n" + memory + "\n" + note + "\n" + string.Join("\n", active.Select(a => a.Text));
                if (!Flag(entry,"forceActivation") && !entry.GetProperty("keys").EnumerateArray().Any(k => Match(k.GetString(), search))) continue;
                active.Add(new(Str(entry,"id"), Str(entry,"displayName"), Str(entry,"text")));
                candidates.Remove(entry); added = true;
            }
        } while (added && candidates.Any(e => Flag(e,"nonStoryActivatable")));
        return active;
    }
    internal static void ApplyPreset(WritingState s, string raw)
    {
        using var doc = JsonDocument.Parse(raw);
        var root = doc.RootElement;
        if (Str(root, "model") != NovelAIWriting.Model || !root.TryGetProperty("parameters", out var p))
            throw new ArgumentException("Choose a preset exported for Xialong.");
        var enabled = p.GetProperty("order").EnumerateArray().Where(e => Flag(e,"enabled")).Select(e => Str(e,"id")).ToHashSet();
        if (enabled.Except(new[]{"temperature","top_k","top_p","min_p"}).Any())
            throw new ArgumentException("This preset has a sampler the writing section cannot apply.");
        s.Temperature = enabled.Contains("temperature") ? p.GetProperty("temperature").GetDouble() : 1;
        s.TopK = enabled.Contains("top_k") ? p.GetProperty("top_k").GetInt32() : null;
        s.TopP = enabled.Contains("top_p") ? p.GetProperty("top_p").GetDouble() : null;
        s.MinP = enabled.Contains("min_p") ? p.GetProperty("min_p").GetDouble() : null;
        s.OutputTokens = p.GetProperty("max_length").GetInt32();
        s.PresencePenalty = p.TryGetProperty("repetition_penalty_presence", out var pp) ? pp.GetDouble() : 0;
        s.FrequencyPenalty = p.TryGetProperty("repetition_penalty_frequency", out var fp) ? fp.GetDouble() : 0;
        if (s.OutputTokens is < 1 or > 1024 || s.Temperature is < 0 or > 2) throw new InvalidDataException("Check the preset temperature and output length.");
        s.PresetName = Str(root, "name");
    }
}
