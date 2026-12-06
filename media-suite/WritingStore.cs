using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NovelAI.MediaSuite;

internal sealed record WritingBlock(int Offset, string Text);
internal sealed record WritingMark(string Page, int Base, int Offset, int BlockIndex);

internal sealed class WritingPage
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Text { get; set; }
    public string Instructions { get; set; }
    internal string Revision => Instructions == null ? Text : Text + ":" + Instructions;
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
    // Private reviewed prose carried into this step. Never part of a saved page until Keep.
    public string Carry { get; set; }
    public string Phase { get; set; } = "planned";
    public string Request { get; set; }
    public string WebsiteBackup { get; set; }
    public string Messages { get; set; }
    public string WindowPage { get; set; }
    public int WindowOffset { get; set; }
    public string Raw { get; set; }
    public string Draft { get; set; }
    public string Note { get; set; }
    public string Error { get; set; }
    public string BeforeKeep { get; set; }
    public string BeforeInstructions { get; set; }
    public int? Offset { get; set; }
    public int? BlockIndex { get; set; }
    public string SourceText { get; set; }
    public string SourceInstructions { get; set; }
    public string PreviousKept { get; set; }
    public string NextUndone { get; set; }
    public bool Instant { get; set; }
    public int? InsertEnd { get; set; }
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
    public WritingMark Mark { get; set; }
    public bool InstructionsLoaded { get; set; }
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
    public bool WebsiteEnabled { get; set; }
    public string WebsiteLink { get; set; }
    public string WebsiteStory { get; set; }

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
            RestoreInstructions(state);
            if (state.Pages.Count == 0) state.Pages.Add(new WritingPage {Text = PutText("")});
            Commit(state, null, state.Source == null ? "new-story" : "import-audited-seed");
        }
        else
        {
            var key = File.ReadAllText(head);
            var state = Load(key);
            var interrupted = state.Jobs.Where(j => j.Phase == "generating").ToArray();
            foreach (var j in interrupted) { j.Phase = "failed"; j.Error = "The Suite closed during generation. Retry when ready."; }
            if (!state.InstructionsLoaded)
            {
                RestoreInstructions(state);
                if (state.Pages.Any(p => p.Instructions != null)) state.StoryVersion++;
                Commit(state, key, "restore-source-instructions");
            }
            else if (interrupted.Length != 0) Commit(state, key, "interrupted-generation");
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
    // Reconstruct the audited reader filter before assigning any original directions.
    // A passage that has been edited since the import keeps the user's version.
    private void RestoreInstructions(WritingState state)
    {
        state.InstructionsLoaded = true;
        if (state.SourceInfo == null) return;
        using var doc = JsonDocument.Parse(Text(state.SourceInfo));
        var metadata = doc.RootElement;
        if (!metadata.TryGetProperty("removed_instruction_blocks", out var expected)
            || !metadata.TryGetProperty("canonical_boundary", out var boundary)) return;
        var source = Utf8.GetBytes(Text(state.Source));
        var end = boundary.GetProperty("utf8_end_exclusive").GetInt32();
        if (end < 0 || end > source.Length || Hash(source[..end]) != boundary.GetProperty("canonical_prefix_sha256").GetString()) return;
        string prefix = Utf8.GetString(source, 0, end);
        var reader = new StringBuilder();
        var blocks = new List<WritingBlock>();
        StringBuilder instruction = null;
        bool after = false;
        for (int start = 0; start < prefix.Length;)
        {
            int newline = prefix.IndexOf('\n', start);
            int next = newline < 0 ? prefix.Length : newline + 1;
            string raw = prefix[start..next], line = raw.Trim();
            start = next;
            if (line.StartsWith('{')) instruction ??= new();
            if (instruction != null)
            {
                instruction.Append(raw);
                if (!line.EndsWith('}')) continue;
                blocks.Add(new(reader.Length, instruction.ToString().Trim()[1..^1].Trim()));
                instruction = null;
                after = true;
                continue;
            }
            if (!after || line.Length != 0) reader.Append(raw);
            after = false;
        }
        if (instruction != null || blocks.Count != expected.GetInt32()
            || Hash(Utf8.GetBytes(reader.ToString())) != metadata.GetProperty("reader_sha256").GetString()) return;
        AttachBlocks(state, Split(reader.ToString()), blocks);
        state.Title = Path.GetFileNameWithoutExtension(metadata.GetProperty("source_file").GetString()).Split(" (")[0];
    }

    private void AttachBlocks(WritingState state, List<WritingPage> original, List<WritingBlock> blocks)
    {
        if (original.Count != state.Pages.Count) return;
        int start = 0, index = 0;
        for (int i = 0; i < original.Count; i++)
        {
            string text = Text(original[i].Text);
            int end = start + text.Length;
            var local = new List<WritingBlock>();
            while (index < blocks.Count && (blocks[index].Offset < end || i == original.Count - 1))
            {
                var block = blocks[index++];
                local.Add(block with { Offset = block.Offset - start });
            }
            if (state.Pages[i].Text == original[i].Text && local.Count != 0)
                SaveBlocks(state.Pages[i], text, local.ToArray());
            start = end;
        }
    }
    internal void SetPreset(WritingState s, string raw)
    {
        WritingContext.ApplyPreset(s, raw); s.Preset = PutText(raw);
    }
    internal T Read<T>(Func<WritingState,T> read)
    {
        lock (gate) { Open(); return read(Load(File.ReadAllText(head))); }
    }
    // Starting in another mode must not import a manuscript or run migrations.
    internal string ExistingLink()
    {
        lock (gate)
        {
            if (!File.Exists(head)) return null;
            var saved = Load(File.ReadAllText(head));
            return saved.WebsiteEnabled && saved.WebsiteStory != null ? saved.WebsiteLink : null;
        }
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
        int depth = 0, start = 0;
        var blocks = new List<WritingBlock>();
        int position = 0;
        foreach (char c in prefix)
        {
            if (c == '{') { if (depth++ == 0) start = position + 1; }
            else if (c == '}' && depth > 0)
            {
                if (--depth == 0) blocks.Add(new(result.Length, prefix[start..position].Trim()));
            }
            else if (depth == 0) result.Append(c);
            position++;
        }
        if (depth != 0) throw new ArgumentException("The endpoint falls inside an author instruction. Choose a complete passage.");
        var accepted = result.ToString();
        if (string.IsNullOrWhiteSpace(accepted)) throw new ArgumentException("The selected lines contain no story text.");
        state.ImportParent = File.ReadAllText(head);
        state.Source = PutText(raw);
        state.SourceInfo = PutText(JsonSerializer.Serialize(new {filename = Path.GetFileName(name), lastLine, filterVersion = 1, readerSha256 = Hash(Utf8.GetBytes(accepted))}, Json));
        state.Title = Path.GetFileNameWithoutExtension(name);
        state.Pages = Split(accepted);
        AttachBlocks(state, state.Pages, blocks);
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
        if (!earlier.InstructionsLoaded) RestoreInstructions(state);
        state.StoryVersion++;
    }
    internal WritingBlock[] Blocks(WritingPage page) => page.Instructions == null ? Array.Empty<WritingBlock>() :
        JsonSerializer.Deserialize<WritingBlock[]>(Text(page.Instructions), Json);

    internal void SaveBlocks(WritingPage page, string text, WritingBlock[] blocks)
    {
        int last = 0, size = 0;
        foreach (var block in blocks)
        {
            if (block?.Text == null || block.Offset < last || (size += block.Text.Length) > 64000 || block.Text.Length > 12000)
                throw new ArgumentException("Check the instruction positions and length.");
            CheckOffset(text, block.Offset);
            last = block.Offset;
        }
        page.Instructions = blocks.Length == 0 ? null : PutText(JsonSerializer.Serialize(blocks, Json));
    }

    private static void CheckOffset(string text, int offset)
    {
        if (offset < 0 || offset > text.Length || offset < text.Length && char.IsLowSurrogate(text[offset]))
            throw new ArgumentException("Choose an insertion point inside the passage.");
    }

    internal int Cursor(WritingPage page, int offset, int? blockIndex)
    {
        CheckOffset(Text(page.Text), offset);
        var blocks = Blocks(page);
        int index = blockIndex ?? blocks.Count(b => b.Offset <= offset);
        if (index < 0 || index > blocks.Length || index > 0 && blocks[index-1].Offset > offset
            || index < blocks.Length && blocks[index].Offset < offset)
            throw new WritingConflict("The instruction at this position changed. Place the cursor again.");
        return index;
    }

    // A full rewrite can change every sentence. Preserve the paragraph boundary
    // of each instruction, and keep end-of-passage instructions at the end.
    internal void RemapInstructions(WritingPage page, string replacement)
    {
        var blocks = Blocks(page);
        if (blocks.Length == 0) return;
        var original = Text(page.Text);
        int oldStart = 0, newStart = 0;
        for (int i = 0; i < blocks.Length; i++)
        {
            int at = blocks[i].Offset;
            while (oldStart < at)
            {
                int newline = original.IndexOf('\n', oldStart, at - oldStart);
                if (newline < 0) break;
                oldStart = newline + 1;
                int next = replacement.IndexOf('\n', newStart);
                newStart = next < 0 ? replacement.Length : next + 1;
            }
            int end = replacement.IndexOf('\n', newStart);
            int position = at == original.Length ? replacement.Length :
                Math.Min(newStart + at - oldStart, end < 0 ? replacement.Length : end);
            if (position < replacement.Length && char.IsLowSurrogate(replacement[position])) position++;
            blocks[i] = blocks[i] with { Offset = position };
        }
        SaveBlocks(page, replacement, blocks);
    }

    internal WritingExcerpt Context(WritingState state, WritingPage page, int? offset, int? blockIndex)
    {
        var parts = new Stack<(string Page, string Text, WritingBlock[] Blocks)>();
        int tokens = 0;
        int first = state.Pages.FindIndex(p => p.Id == page.Id);
        // Read whole pages through the cursor. Allow for BPE merges at page
        // boundaries. The final budget includes directions and story settings.
        for (int i = first; i >= 0 && tokens < XialongContext.Maximum + 1024; i--)
        {
            var current = i == first ? page : state.Pages[i];
            var text = Text(current.Text);
            var blocks = Blocks(current);
            if (current == page && offset.HasValue)
            {
                blocks = blocks[..Cursor(page, offset.Value, blockIndex)];
                text = text[..offset.Value];
            }
            parts.Push((current.Id, text, blocks));
            tokens += WritingTokens.Count(text);
        }
        var prose = new StringBuilder();
        var directions = new List<WritingBlock>();
        var pages = new List<(string Page, int Start)>();
        foreach (var part in parts)
        {
            pages.Add((part.Page, prose.Length));
            foreach (var block in part.Blocks)
                directions.Add(block with {Offset = prose.Length + block.Offset});
            prose.Append(part.Text);
        }
        return new(prose.ToString(), directions.ToArray(), pages);
    }
}
