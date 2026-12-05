using Microsoft.AspNetCore.Http;
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace NovelAI.MediaSuite;

internal sealed class WritingInput
{
    public string Page { get; set; }
    public int? Version { get; set; }
    public int Base { get; set; } = -1;
    public string Hash { get; set; }
    public string Id { get; set; }
    public string Parent { get; set; }
    public string Text { get; set; }
    public string Direction { get; set; } = "";
    public string Lore { get; set; } = "";
    public string Evidence { get; set; } = "";
    public string Intent { get; set; } = "continue";
    public bool ChatReview { get; set; }
    public string Note { get; set; }
    public string Token { get; set; }
    public double Temperature { get; set; } = 0.85;
    public int OutputTokens { get; set; } = 192;
    public int LastLine { get; set; }
    public string Name { get; set; }
    public string Memory { get; set; }
    public string AuthorsNote { get; set; }
    public string Lorebook { get; set; }
    public string Preset { get; set; }
    public int? ContextVersion { get; set; }
}

internal sealed class WritingDesk
{
    private readonly WritingStore store;
    private readonly NovelAIWriting provider;
    private readonly string secret;
    private readonly SemaphoreSlim generation = new(1, 1);
    internal WritingDesk(string profile, NovelAIWriting provider = null)
    {
        store = new WritingStore(profile);
        secret = Path.Combine(profile, "writing", "novelai.dpapi");
        this.provider = provider ?? new NovelAIWriting();
    }
    private object Snapshot(WritingState s, WritingInput x)
    {
        if (s.Version == x.Version) return new {unchanged = true};
        var page = s.Pages.Find(p => p.Id == x.Page) ?? s.Pages[^1];
        var jobs = s.Jobs.Where(j => j.Page == page.Id && (j.Phase != "kept" || j.KeptAt == s.StoryVersion))
            .Select(j => new {j.Id, j.Phase, j.Direction, j.Intent, j.ChatReview, j.Error, j.Note, j.Base, j.ContextVersion,
                hash = j.Draft, text = j.Phase == "draft" ? store.Text(j.Draft) : null});
        var active = s.Jobs.LastOrDefault(j => j.Page != page.Id && j.Phase is "draft" or "planned" or "review"
            && s.Pages.Any(p => p.Id == j.Page));
        return new {s.Version, s.StoryVersion, s.Title, page = page.Id, hash = page.Text, text = store.Text(page.Text),
            pages = s.Pages.Select(p => p.Id), jobs, incomingPage = active?.Page, configured = File.Exists(secret),
            s.Temperature, s.OutputTokens, s.PresetName, s.TopK, s.TopP, s.MinP, s.PresencePenalty, s.FrequencyPenalty,
            s.ContextVersion, s.LoreCount, s.PilotAt, canRestore = s.ImportParent != null};
    }
    private static void CheckText(string text)
    {
        if (text == null || text.Length > 300000) throw new ArgumentException("Passage text is missing or too long.");
        if (text.Contains('{') || text.Contains('}')) throw new ArgumentException("Put brace-delimited author instructions in the direction field before saving story prose.");
    }
    private object NewPlan(WritingState s, WritingInput x)
    {
        if (!Guid.TryParseExact(x.Id, "N", out _)) throw new ArgumentException("A unique plan ID is required.");
        var parent = x.Parent == null ? null : s.Job(x.Parent);
        var lore = x.Lore == "" ? parent?.Lore ?? "" : x.Lore;
        var evidence = x.Evidence == "" ? parent?.Evidence ?? "" : x.Evidence;
        var chatReview = x.ChatReview || parent?.ChatReview == true;
        var existing = s.Jobs.Find(j => j.Id == x.Id);
        if (existing != null)
        {
            if (existing.Page != x.Page || existing.Base != x.Base || existing.Direction != x.Direction || existing.Lore != lore
                || existing.Intent != x.Intent || existing.Parent != x.Parent || existing.Evidence != evidence || existing.ChatReview != chatReview)
                throw new WritingConflict("That plan ID already belongs to another request.");
            return new {existing.Id, existing.Phase};
        }
        s.CheckVersion(x.Base);
        if (x.ContextVersion.HasValue && x.ContextVersion != s.ContextVersion) throw new WritingConflict("Story context changed. Review the current Memory and Lorebook.");
        var page = s.Page(x.Page);
        if (x.Intent is not ("continue" or "revise") || x.Direction == null || x.Direction.Length > 12000
            || x.Lore == null || x.Lore.Length > 16000 || x.Evidence == null || x.Evidence.Length > 8000)
            throw new ArgumentException("Check the plan intent, direction and lore.");
        if (parent != null && parent.Page != page.Id) throw new ArgumentException("Choose a draft from this passage.");
        var j = new WritingJob {Id = x.Id, Page = page.Id, Base = x.Base, Intent = x.Intent, Direction = x.Direction,
            Lore = lore, Evidence = evidence, ChatReview = chatReview, Parent = x.Parent, ContextVersion = s.ContextVersion};
        s.Jobs.Add(j);
        return new {j.Id, j.Phase};
    }
    private async Task<object> Generate(string id)
    {
        var send = store.Change("generation-requested", s => {
            var j = s.Job(id);
            if (j.Phase != "planned") throw new WritingConflict("This request has already been used. Choose Retry for a new generation.");
            s.CheckVersion(j.Base);
            if (s.Jobs.Any(other => other.Phase == "generating")) throw new WritingConflict("A generation is already running.");
            if (j.ContextVersion != s.ContextVersion) throw new WritingConflict("Story context changed. Retry from the current Memory and Lorebook.");
            var key = Credential();
            var page = s.Page(j.Page);
            string prior = j.Parent == null || j.Direction.Length == 0 ? "" : store.Text(s.Job(j.Parent).Draft);
            var context = store.Context(s, page);
            var entries = WritingContext.Activate(store.Text(s.Lorebook), context, j.Direction, s.Memory, s.AuthorsNote);
            var body = NovelAIWriting.Prepare(context, store.Text(page.Text), j, prior, s, entries);
            j.Request = store.PutText(body);
            j.Phase = "generating";
            return (key, body);
        });
        string reply;
        try { reply = await provider.Generate(send.key, send.body); }
        catch (Exception error)
        {
            var message = error is InvalidOperationException ? error.Message : "The NovelAI request failed. Retry when ready.";
            return store.Change<object>("generation-failed", s => {
                var j = s.Job(id); j.Error = message; j.Phase = "failed"; return new {j.Id, j.Phase, j.Error};
            });
        }
        return store.Change<object>("generation-received", s => {
            var j = s.Job(id);
            j.Raw = j.Draft = store.PutText(reply);
            j.Phase = j.ChatReview ? "review" : "draft";
            return new {j.Id, j.Phase};
        });
    }
    private string Credential()
    {
        if (!File.Exists(secret)) throw new ArgumentException("Add your persistent NovelAI API token in Writing settings to generate.");
        return WritingStore.Utf8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(secret), null, DataProtectionScope.CurrentUser));
    }
    private async Task<object> Pilot()
    {
        var setup = store.Read(s => {
            // Only the sampling settings accompany this standalone connection test.
            s.Memory = s.AuthorsNote = ""; s.OutputTokens = Math.Min(64,s.OutputTokens);
            var job = new WritingJob {Intent="continue", Direction="", Lore=""};
            var req = NovelAIWriting.Prepare("The station clock struck midnight. At the ticket window,", "", job, "", s, new());
            return (key:Credential(), req);
        });
        var result = await provider.Generate(setup.key, setup.req);
        return store.Change<object>("connection-test", s => {
            s.PilotAt = DateTimeOffset.UtcNow; s.PilotResult = store.PutText(result); return new {s.PilotAt, text = result};
        });
    }
    private object Mutate(string action, WritingState s, WritingInput x)
    {
        switch (action)
        {
            case "configure":
                if (!double.IsFinite(x.Temperature) || x.Temperature is < 0 or > 2 || x.OutputTokens is < 1 or > 1024)
                    throw new ArgumentException("Choose a temperature from 0 to 2 and an output length from 1 to 1024.");
                if (!string.IsNullOrWhiteSpace(x.Token))
                {
                    var key = x.Token.Trim();
                    if (key.Length > 8192 || key.Any(c => c < 33 || c > 126)) throw new ArgumentException("Check the persistent API token.");
                    File.WriteAllBytes(secret + ".new", ProtectedData.Protect(WritingStore.Utf8.GetBytes(key), null, DataProtectionScope.CurrentUser));
                    File.Move(secret + ".new", secret, true);
                }
                if (x.Preset != null) store.SetPreset(s,x.Preset);
                else { s.Temperature = x.Temperature; s.OutputTokens = x.OutputTokens; }
                return new {configured = File.Exists(secret)};
            case "save-context":
                if (x.ContextVersion != s.ContextVersion) throw new WritingConflict("The story context changed in another window. Reopen it before saving.");
                if (x.Memory == null || x.AuthorsNote == null || x.Memory.Length + x.AuthorsNote.Length > 64000)
                    throw new ArgumentException("Check the Memory and Author’s Note length.");
                if (x.Lorebook != null) store.SetBook(s, x.Lorebook);
                s.Memory = x.Memory; s.AuthorsNote = x.AuthorsNote; s.ContextVersion++;
                return new {s.ContextVersion};
            case "import":
                s.CheckVersion(x.Base);
                if (string.IsNullOrWhiteSpace(x.Name) || x.Text == null || WritingStore.Utf8.GetByteCount(x.Text) > WritingStore.MaxTextBytes)
                    throw new ArgumentException("Choose a UTF-8 story TXT up to 8 MiB.");
                store.Import(s, x.Text, x.Name, x.LastLine);
                return new {page = s.Pages[^1].Id};
            case "restore-import":
                s.CheckVersion(x.Base); store.RestoreImport(s); return new {page = s.Pages[^1].Id};
            case "save":
                var page = s.Page(x.Page);
                if (page.Text != x.Hash) throw new WritingConflict("A newer edit is saved for this passage. Your copy is still in the editor.");
                CheckText(x.Text);
                page.Text = store.PutText(x.Text); s.StoryVersion++;
                return new {hash = page.Text, s.StoryVersion};
            case "plan": return NewPlan(s, x);
        }
        var j = s.Job(x.Id);
        switch (action)
        {
            case "deliver":
                if (j.Phase != "review") throw new WritingConflict("Only a generated response awaiting chat review can be delivered.");
                if ((x.Note?.Length ?? 0) > 12000) throw new ArgumentException("Shorten the review note.");
                if (x.Text != null) { CheckText(x.Text); j.Draft = store.PutText(x.Text); }
                j.Note = x.Note; j.Phase = "draft"; break;
            case "save-draft":
                if (j.Phase != "draft" || j.Draft != x.Hash) throw new WritingConflict("This draft changed. Your edit is still in the editor.");
                CheckText(x.Text); j.Draft = store.PutText(x.Text); break;
            case "keep":
                if (j.Phase != "draft" || j.Draft != x.Hash) throw new WritingConflict("Review the latest draft before keeping it.");
                s.CheckVersion(j.Base);
                if (j.ContextVersion != s.ContextVersion) throw new WritingConflict("Story context changed. Review a fresh draft before keeping it.");
                var page = s.Page(j.Page);
                var draft = store.Text(j.Draft);
                CheckText(draft);
                if (string.IsNullOrWhiteSpace(draft)) throw new ArgumentException("The draft is empty.");
                j.BeforeKeep = page.Text;
                string text = draft;
                if (j.Intent == "continue")
                {
                    string before = store.Text(page.Text);
                    bool space = before.Length > 0 && !char.IsWhiteSpace(before[^1]) && !char.IsWhiteSpace(draft[0])
                        && !char.IsPunctuation(draft[0]);
                    text = before + (space ? " " : "") + draft;
                }
                if (s.Pages[^1] != page && store.Text(j.BeforeKeep).EndsWith('\n') && !text.EndsWith('\n')) text += "\n";
                page.Text = store.PutText(text);
                j.Phase = "kept"; j.KeptAt = ++s.StoryVersion; break;
            case "undo-keep":
                if (j.Phase != "kept") throw new WritingConflict("This draft has not been kept.");
                s.CheckVersion(j.KeptAt);
                s.Page(j.Page).Text = j.BeforeKeep; j.Base = ++s.StoryVersion; j.Phase = "draft"; break;
            case "dismiss":
                if (j.Phase is not ("draft" or "failed" or "planned" or "review")) throw new WritingConflict("This request changed.");
                // Keep the prior phase so an undismissed chat response still needs review.
                j.Phase = "dismissed-" + j.Phase; break;
            case "restore-draft":
                if (!j.Phase.StartsWith("dismissed-", StringComparison.Ordinal)) throw new WritingConflict("This draft is already open.");
                j.Phase = j.Phase["dismissed-".Length..]; break;
            default: throw new ArgumentException("Unknown writing action.");
        }
        return new {j.Id, j.Phase, hash = j.Draft};
    }
    internal async Task<object> Execute(string action, WritingInput x)
    {
        switch (action)
        {
            case "snapshot": return store.Read(s => Snapshot(s, x));
            case "context": return store.Read(s => {
                var p = s.Page(x.Page);
                string accepted = store.Context(s,p);
                var entries = WritingContext.Activate(store.Text(s.Lorebook),accepted,x.Direction ?? "",s.Memory,s.AuthorsNote);
                return new {page = p.Id, s.StoryVersion, s.ContextVersion, accepted, passage = store.Text(p.Text), source = s.Source,
                    provenance = store.Text(s.SourceInfo), s.Memory, s.AuthorsNote, s.LoreCount, entries};
            });
            case "response": return store.Read(s => {
                var j = s.Job(x.Id);
                return new {j.Id, j.Page, j.Base, j.Phase, j.Direction, j.Lore, j.Evidence, j.Note, j.Error, currentRevision = s.StoryVersion,
                    request = store.Text(j.Request), response = store.Text(j.Raw), draft = store.Text(j.Draft)};
            });
            case "export": return store.Read(s => new {text = string.Concat(s.Pages.Select(p => store.Text(p.Text))), s.Title});
            case "generate": case "pilot":
                if (!await generation.WaitAsync(0)) throw new WritingConflict("A generation is already running.");
                try { return action == "pilot" ? await Pilot() : await Generate(x.Id); }
                finally { generation.Release(); }
            default: return store.Change(action, s => Mutate(action, s, x));
        }
    }
    internal async Task Handle(HttpContext ctx, string action)
    {
        var req = ctx.Request;
        if (!req.HasJsonContentType() || req.ContentLength == null || req.ContentLength > (action == "import" ? 32L << 20 : 2L << 20))
        { ctx.Response.StatusCode = 413; return; }
        try
        {
            var input = await req.ReadFromJsonAsync<WritingInput>() ?? throw new ArgumentException("Missing writing request.");
            var result = await Execute(action, input);
            await ctx.Response.WriteAsJsonAsync(result);
        }
        catch (Exception error) when (!ctx.RequestAborted.IsCancellationRequested)
        {
            ctx.Response.StatusCode = error is WritingConflict ? 409 : 400;
            var message = error switch {
                WritingConflict or ArgumentException or InvalidDataException or InvalidOperationException => error.Message,
                CryptographicException => "Windows could not unlock the NovelAI token. Enter it again in Writing settings.",
                IOException or UnauthorizedAccessException => "The Suite could not read or save the private writing workspace. Check disk space, the source files and folder access.",
                _ => "The writing request could not be completed. Reopen the section and try again."
            };
            await ctx.Response.WriteAsJsonAsync(new {error = message});
        }
    }
}
