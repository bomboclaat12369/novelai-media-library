using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NovelAI.MediaSuite;

internal sealed class WritingPage
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Text { get; set; }
}

internal sealed class WritingJob
{
    public string Id { get; set; }
    public string Page { get; set; }
    public int Base { get; set; }
    public int ContextVersion { get; set; }
    public string Intent { get; set; }
    public bool ChatReview { get; set; }
    public string Direction { get; set; }
    public string Lore { get; set; }
    public string Evidence { get; set; }
    public string Parent { get; set; }
    public string Phase { get; set; } = "planned";
    public string Request { get; set; }
    public string Raw { get; set; }
    public string Draft { get; set; }
    public string Note { get; set; }
    public string Error { get; set; }
    public string BeforeKeep { get; set; }
    public int KeptAt { get; set; }
}

internal sealed class WritingState
{
    public int Schema { get; set; } = 1;
    public int Version { get; set; }
    public int StoryVersion { get; set; }
    public string Previous { get; set; }
    public string Action { get; set; }
    public DateTimeOffset At { get; set; }
    public string Source { get; set; }
    public string SourceInfo { get; set; }
    public string ImportParent { get; set; }
    public string Title { get; set; } = "My story";
    public List<WritingPage> Pages { get; set; } = new();
    public List<WritingJob> Jobs { get; set; } = new();
    public double Temperature { get; set; } = 0.85;
    public int OutputTokens { get; set; } = 192;
    public string Memory { get; set; } = "";
    public string AuthorsNote { get; set; } = "";
    public string Lorebook { get; set; }
    public int LoreCount { get; set; }
    public int ContextVersion { get; set; }
    public string Preset { get; set; }
    public string PresetName { get; set; } = "Xialong";
    public int? TopK { get; set; } = 250;
    public double? TopP { get; set; } = 0.95;
    public double? MinP { get; set; }
    public double PresencePenalty { get; set; }
    public double FrequencyPenalty { get; set; }
    public DateTimeOffset? PilotAt { get; set; }
    public string PilotResult { get; set; }

    public WritingPage Page(string id) => string.IsNullOrEmpty(id) ? Pages[^1] :
        Pages.Find(p => p.Id == id) ?? throw new WritingConflict("This passage belongs to an earlier import. Reopen the current story.");
    public WritingJob Job(string id) => Jobs.Find(j => j.Id == id) ?? throw new ArgumentException("Unknown draft.");
    public void CheckVersion(int expected)
    {
        if (StoryVersion != expected) throw new WritingConflict("The accepted story has changed. Review the current passage before continuing.");
    }
}

internal sealed class WritingConflict : Exception { public WritingConflict(string message) : base(message) { } }

// Blobs and commit records are immutable. The one atomic head replacement commits a complete
// change, including its parent, source, instructions, original output and acceptance decision.
// The desktop host is the sole writer. Both the UI and the local chat bridge use its transaction lock.
internal sealed class WritingStore
{
    internal static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    internal static readonly UTF8Encoding Utf8 = new(false, true);
    internal const int MaxTextBytes = 8 * 1024 * 1024;
    private readonly string root, head, profile;
    private readonly object gate = new();
    private bool opened;
    internal WritingStore(string profile)
    {
        this.profile = profile;
        root = Path.Combine(profile, "writing");
        head = Path.Combine(root, "head");
    }
    private static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private string Put(byte[] bytes)
    {
        var hash = Hash(bytes);
        var file = Path.Combine(root, "objects", hash);
        if (File.Exists(file)) return hash;
        var temp = file + "." + Guid.NewGuid().ToString("N");
        try
        {
            using (var f = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                using (var zip = new GZipStream(f, CompressionLevel.Fastest, true)) zip.Write(bytes);
                f.Flush(true);
            }
            File.Move(temp, file);
        }
        finally { File.Delete(temp); }
        return hash;
    }
    internal string Text(string key)
    {
        if (key == null) return "";
        if (key.Length != 64 || !key.All(Uri.IsHexDigit)) throw new InvalidDataException("Invalid private writing record.");
        using var f = File.OpenRead(Path.Combine(root, "objects", key));
        using var zip = new GZipStream(f, CompressionMode.Decompress);
        using var bytes = new MemoryStream();
        zip.CopyTo(bytes);
        var content = bytes.ToArray();
        if (Hash(content) != key) throw new InvalidDataException("A private writing record failed verification.");
        return Utf8.GetString(content);
    }
    internal string PutText(string value) => Put(Utf8.GetBytes(value));
    private WritingState Load(string key)
    {
        var state = JsonSerializer.Deserialize<WritingState>(Text(key), Json);
        if (state?.Schema != 1) throw new InvalidDataException("This writing workspace needs a compatible Suite version.");
        return state;
    }
    private void Commit(WritingState state, string previous, string action)
    {
        state.Version++;
        state.Previous = previous;
        state.Action = action;
        state.At = DateTimeOffset.UtcNow;
        var key = Put(JsonSerializer.SerializeToUtf8Bytes(state, Json));
        var temp = head + ".new";
        using (var f = new FileStream(temp, FileMode.Create, FileAccess.Write, FileShare.None))
        { f.Write(Encoding.ASCII.GetBytes(key)); f.Flush(true); }
        File.Move(temp, head, true);
    }
    private void Open()
    {
        if (opened) return;
        Directory.CreateDirectory(Path.Combine(root, "objects"));
        if (!File.Exists(head))
        {
            var state = new WritingState();
            Bootstrap(state);
            if (state.Pages.Count == 0) state.Pages.Add(new WritingPage {Text = PutText("")});
            Commit(state, null, state.Source == null ? "new-story" : "import-audited-seed");
        }
        else
        {
            var key = File.ReadAllText(head);
            var state = Load(key);
            var interrupted = state.Jobs.Where(j => j.Phase == "generating").ToArray();
            foreach (var j in interrupted) { j.Phase = "failed"; j.Error = "The Suite closed during generation. Retry when ready."; }
            if (interrupted.Length != 0) Commit(state, key, "interrupted-generation");
        }
        opened = true;
    }
    private void Bootstrap(WritingState state)
    {
        var record = Path.Combine(profile, "main-workspace.txt");
        if (!File.Exists(record)) return;
        var workspace = File.ReadAllText(record).Trim();
        if (!Path.IsPathFullyQualified(workspace)) return;
        var privateRoot = Path.Combine(workspace, "novelai-story", "private");
        var seeds = Path.Combine(privateRoot, "writing-seed");
        if (!Directory.Exists(seeds)) return;
        var candidates = Directory.GetDirectories(seeds).Where(d => File.Exists(Path.Combine(d, "source.json"))).Take(2).ToArray();
        if (candidates.Length != 1) return;
        var dir = candidates[0];
        var info = File.ReadAllBytes(Path.Combine(dir, "source.json"));
        using var doc = JsonDocument.Parse(info);
        var m = doc.RootElement;
        string Name(string property)
        {
            var name = m.GetProperty(property).GetString();
            if (string.IsNullOrWhiteSpace(name) || name != Path.GetFileName(name) || name == ".." || name == ".")
                throw new InvalidDataException("Invalid filename in the private seed.");
            return name;
        }
        var original = File.ReadAllBytes(Path.Combine(privateRoot, Name("source_id"), Name("source_file")));
        var reader = File.ReadAllBytes(Path.Combine(dir, Name("reader_file")));
        var boundary = m.GetProperty("canonical_boundary");
        var end = boundary.GetProperty("utf8_end_exclusive").GetInt32();
        if (end < 0 || end > original.Length || reader.Length != m.GetProperty("reader_bytes").GetInt32()
            || Hash(original) != m.GetProperty("source_sha256").GetString() || Hash(reader) != m.GetProperty("reader_sha256").GetString()
            || Hash(original[..end]) != boundary.GetProperty("canonical_prefix_sha256").GetString())
            throw new InvalidDataException("The audited story source or reader copy changed. Check the private seed before importing.");
        state.Source = Put(original);
        state.SourceInfo = Put(info);
        state.Pages = Split(Utf8.GetString(reader));
        state.StoryVersion = 1;
        string Optional(string name) => File.Exists(Path.Combine(dir,name)) ? File.ReadAllText(Path.Combine(dir,name)) : null;
        state.Memory = Optional("memory.txt") ?? "";
        state.AuthorsNote = Optional("authors-note.txt") ?? "";
        if (Optional("lorebook.lorebook") is string book) SetBook(state, book);
        if (Optional("generation.preset") is string preset) SetPreset(state, preset);
    }
    internal void SetBook(WritingState s, string raw)
    {
        s.LoreCount = WritingContext.CheckBook(raw); s.Lorebook = PutText(raw);
    }
    internal void SetPreset(WritingState s, string raw)
    {
        WritingContext.ApplyPreset(s, raw); s.Preset = PutText(raw);
    }
    internal T Read<T>(Func<WritingState,T> read)
    {
        lock (gate) { Open(); return read(Load(File.ReadAllText(head))); }
    }
    internal T Change<T>(string action, Func<WritingState,T> change)
    {
        lock (gate)
        {
            Open();
            var key = File.ReadAllText(head);
            var state = Load(key);
            var result = change(state);
            Commit(state, key, action);
            return result;
        }
    }
    private List<WritingPage> Split(string text)
    {
        var pages = new List<WritingPage>();
        int start = 0;
        do
        {
            int end = Math.Min(text.Length, start + 6500);
            if (end < text.Length)
            {
                var newline = text.LastIndexOf('\n', end - 1, Math.Min(3000, end - start));
                if (newline >= start) end = newline + 1;
                else if (char.IsHighSurrogate(text[end - 1])) end--;
            }
            pages.Add(new WritingPage {Text = PutText(text[start..end])});
            start = end;
        } while (start < text.Length);
        return pages;
    }
    internal void Import(WritingState state, string raw, string name, int lastLine)
    {
        var lines = raw.TrimStart('\uFEFF').ReplaceLineEndings("\n").Split('\n');
        if (lastLine < 1 || lastLine > lines.Length) throw new ArgumentException("Choose the last accepted line of this export.");
        string prefix = string.Join("\n", lines.Take(lastLine));
        var result = new StringBuilder();
        int depth = 0;
        foreach (char c in prefix)
        {
            if (c == '{') depth++;
            else if (c == '}' && depth > 0) depth--;
            else if (depth == 0) result.Append(c);
        }
        if (depth != 0) throw new ArgumentException("The endpoint falls inside an author instruction. Choose a complete passage.");
        var accepted = result.ToString();
        if (string.IsNullOrWhiteSpace(accepted)) throw new ArgumentException("The selected lines contain no story text.");
        state.ImportParent = File.ReadAllText(head);
        state.Source = PutText(raw);
        state.SourceInfo = PutText(JsonSerializer.Serialize(new {filename = Path.GetFileName(name), lastLine, filterVersion = 1, readerSha256 = Hash(Utf8.GetBytes(accepted))}, Json));
        state.Title = Path.GetFileNameWithoutExtension(name);
        state.Pages = Split(accepted);
        state.StoryVersion++;
    }
    internal void RestoreImport(WritingState state)
    {
        if (state.ImportParent == null) throw new ArgumentException("No earlier working copy is available.");
        var earlier = Load(state.ImportParent);
        state.ImportParent = File.ReadAllText(head);
        state.Pages = earlier.Pages;
        state.Source = earlier.Source;
        state.SourceInfo = earlier.SourceInfo;
        state.Title = earlier.Title;
        state.StoryVersion++;
    }
    internal string Context(WritingState state, WritingPage page)
    {
        const int limit = 24000;
        var parts = new Stack<string>();
        int left = limit;
        for (int i = state.Pages.IndexOf(page); i >= 0 && left > 0; i--)
        {
            var text = Text(state.Pages[i].Text);
            int start = Math.Max(0, text.Length - left);
            if (start < text.Length && char.IsLowSurrogate(text[start])) start++;
            parts.Push(text[start..]);
            left -= text.Length - start;
        }
        return string.Concat(parts);
    }
}
