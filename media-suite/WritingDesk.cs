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
    // Present only for the continuous editor. The bridge still reads a single section.
    public System.Collections.Generic.Dictionary<string,string> Revisions { get; set; }
    public int? Version { get; set; }
    public int Base { get; set; } = -1;
    public string Hash { get; set; }
    public string Id { get; set; }
    public string Parent { get; set; }
    public string Carry { get; set; }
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
    public int? TopK { get; set; }
    public double? TopP { get; set; }
    public int LastLine { get; set; }
    public string Name { get; set; }
    public string Memory { get; set; }
    public string AuthorsNote { get; set; }
    public string Lorebook { get; set; }
    public string Preset { get; set; }
    public int? ContextVersion { get; set; }
    public WritingBlock[] Blocks { get; set; }
    public int? Offset { get; set; }
    public int? BlockIndex { get; set; }
    public bool Instant { get; set; }
}

internal sealed class WritingDesk
{
    private readonly WritingStore store;
    private readonly NovelAIWriting provider;
    private readonly string secret;
    private readonly SemaphoreSlim generation = new(1, 1);
    private readonly WebsiteSession edge;
    internal bool AwaitingWebsite => edge.AwaitingWebsite;
    internal Action WakeTabs { get; set; }
    internal object PrepareWebsite(string folder,Uri address,string url) =>
        WebsiteSetup.Prepare(store,folder,address,url);
    internal object InstalledWebsite(string folder,Uri address) =>
        WebsiteSetup.Installed(store,folder,address);
    internal WritingDesk(string profile, NovelAIWriting provider = null, TimeSpan? deliveryLimit=null)
    {
        edge=new WebsiteSession(deliveryLimit);
        store = new WritingStore(profile);
        secret = Path.Combine(profile, "writing", "novelai.dpapi");
        this.provider = provider ?? new NovelAIWriting();
    }
    private object Snapshot(WritingState s, WritingInput x)
    {
        if (s.Version == x.Version) return new {unchanged = true};
        var page = s.Pages.Find(p => p.Id == x.Page) ?? s.Pages[^1];
        var ids = x.Revisions == null ? null : s.Pages.Select(p => p.Id).ToHashSet();
        var changes = s.Pages.Where(p => x.Revisions != null &&
                (!x.Revisions.TryGetValue(p.Id, out var revision) || revision != p.Revision))
            .Select(p => new {p.Id, hash = p.Revision, text = store.Text(p.Text), blocks = store.Blocks(p)}).ToArray();
        var jobs = s.Jobs.Where(j => j.Phase != "continued" && (ids?.Contains(j.Page) ?? (j.Page == page.Id)) && (j.Phase != "kept" || j.KeptAt == s.StoryVersion))
            .Select(j => new {j.Id, j.Page, j.Phase, j.Direction, j.Intent, j.ChatReview, j.Error, j.Note, j.Base, j.ContextVersion,
                j.Offset, j.BlockIndex, j.Instant, j.InsertEnd, hash = j.Draft, text = j.Phase == "draft" ? store.Text(j.Draft) : null});
        var active = s.Jobs.LastOrDefault(j => j.Page != page.Id && j.Phase is "draft" or "planned" or "review"
            && s.Pages.Any(p => p.Id == j.Page));
        return new {s.Version, s.StoryVersion, s.Title, page = page.Id, hash = page.Revision, text = store.Text(page.Text),
            blocks = store.Blocks(page), mark = s.Mark?.Base == s.StoryVersion ? s.Mark : null,
            pages = s.Pages.Select(p => p.Id), changes, jobs, incomingPage = active?.Page, configured = s.WebsiteEnabled || File.Exists(secret),
            websiteEnabled=s.WebsiteEnabled, tokenSaved=File.Exists(secret), link=s.WebsiteLink, websiteStory=s.WebsiteStory,
            s.Temperature, s.OutputTokens, s.PresetName, s.TopK, s.TopP, s.MinP, s.PresencePenalty, s.FrequencyPenalty,
            s.ContextVersion, s.LoreCount, s.PilotAt, canRestore = s.ImportParent != null};
    }
    private static void CheckText(string text)
    {
        if (text == null || text.Length > 300000) throw new ArgumentException("Passage text is missing or too long.");
        if (text.Contains('{') || text.Contains('}')) throw new ArgumentException("Put directions in an Instruct Block. Remove stray braces from the prose.");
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
                || existing.Intent != x.Intent || existing.Parent != x.Parent || existing.Evidence != evidence || existing.ChatReview != chatReview
                || existing.Offset != x.Offset || x.BlockIndex.HasValue && existing.BlockIndex != x.BlockIndex || existing.Instant != x.Instant
                || (existing.Carry == null ? null : store.Text(existing.Carry)) != x.Carry)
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
        if (x.Instant && (chatReview || !x.Offset.HasValue) || x.Offset.HasValue && x.Intent != "continue")
            throw new ArgumentException("Choose an inline continuation or a reviewed passage revision.");
        var source = page;
        if (parent?.Phase == "kept")
        {
            s.CheckVersion(parent.KeptAt);
            if (!parent.Instant || x.Offset != parent.Offset || x.BlockIndex != parent.BlockIndex)
                throw new WritingConflict("Choose the previous inline generation to retry.");
            source = Original(parent);
        }
        else if (parent?.Offset != null && parent.Base != s.StoryVersion)
            throw new WritingConflict("The text changed. Place the cursor at the new location and generate again.");
        var j = new WritingJob {Id = x.Id, Page = page.Id, Base = x.Base, Intent = x.Intent, Direction = x.Direction,
            Offset = x.Offset, BlockIndex = x.Offset.HasValue ? store.Cursor(source, x.Offset.Value, x.BlockIndex) : null,
            SourceText = source.Text, SourceInstructions = source.Instructions, Instant = x.Instant,
            Lore = lore, Evidence = evidence, ChatReview = chatReview, Parent = x.Parent, ContextVersion = s.ContextVersion};
        if (x.Carry != null)
        {
            CheckText(x.Carry);
            if (string.IsNullOrWhiteSpace(x.Carry) || x.Carry.Length > 60000 || x.Carry.Contains('\r'))
                throw new ArgumentException("Supply the reviewed prose with LF line breaks, up to 60,000 characters.");
            RequireReview(s, j, parent);
            j.Carry = store.PutText(x.Carry);
        }
        s.Jobs.Add(j);
        return new {j.Id, j.Phase};
    }
    private static void RequireReview(WritingState s, WritingJob next, WritingJob previous)
    {
        if (!s.WebsiteEnabled || !next.ChatReview || next.Instant || next.Intent != "continue" || next.Lore.Length != 0 ||
            previous is not {Phase:"review", ChatReview:true, Intent:"continue", Raw:not null, WebsiteBackup:not null} ||
            previous.Base != next.Base || previous.ContextVersion != next.ContextVersion || previous.Page != next.Page ||
            previous.Offset != next.Offset || previous.BlockIndex != next.BlockIndex ||
            previous.SourceText != next.SourceText || previous.SourceInstructions != next.SourceInstructions)
            throw new WritingConflict("Continue only a pending website review at the same story revision and cursor.");
    }
    private void Receive(WritingState s, WritingJob j, string reply)
    {
        j.Raw = store.PutText(reply);
        var prefix = store.Text(j.Carry);
        j.Draft = store.PutText(prefix + reply.ReplaceLineEndings("\n"));
        if (j.Carry != null && s.Job(j.Parent).Phase == "review")
            s.Job(j.Parent).Phase = "continued";
    }
    private static WritingPage Original(WritingJob job) =>
        new() {Id = job.Page, Text = job.SourceText, Instructions = job.SourceInstructions};
    private async Task<object> Generate(string id)
    {
        WebsiteRequest native=null;
        var send = store.Change("generation-requested", s => {
            var j = s.Job(id);
            if (j.Phase != "planned") throw new WritingConflict("This request has already been used. Choose Retry for a new generation.");
            s.CheckVersion(j.Base);
            if (s.Jobs.Any(other => other.Phase == "generating")) throw new WritingConflict("A generation is already running.");
            if (j.ContextVersion != s.ContextVersion) throw new WritingConflict("Story context changed. Retry from the current Memory and Lorebook.");
            var page = j.SourceText == null ? s.Page(j.Page) : Original(j);
            if (j.Carry != null) RequireReview(s, j, s.Job(j.Parent));
            if(s.WebsiteEnabled)
            {
                if(j.Intent!="continue" || j.Lore.Length!=0)
                    throw new ArgumentException("Website mode uses the linked story’s lore. Use a continuation or an inline direction.");
                var parent=j.Parent==null ? null : s.Job(j.Parent);
                string retry=j.Carry==null && parent?.Carry==null && parent?.Raw!=null && parent.Direction==j.Direction && parent.Offset==j.Offset &&
                    parent.BlockIndex==j.BlockIndex && parent.SourceText==j.SourceText &&
                    parent.SourceInstructions==j.SourceInstructions ? j.Parent : null;
                native=WebsiteRequest.Create(store,s,j,page,retry);
                j.Request=store.PutText(JsonSerializer.Serialize(new {path="website",native.Rows,native.RetryOf},WritingStore.Json));
                j.Phase="generating";
                return (key:"website",body:"");
            }
            var key = Credential();
            string prior = j.Parent == null || j.Direction.Length == 0 || j.Instant ||
                (!j.ChatReview && j.Direction == s.Job(j.Parent).Direction) ? "" : store.Text(s.Job(j.Parent).Draft);
            var excerpt = store.Context(s, page, j.Offset, j.BlockIndex);
            var prompt = XialongContext.Build(excerpt, s, j, store.Text(s.Lorebook), store.Text(page.Text), prior);
            var body = NovelAIWriting.Prepare(prompt, s);
            j.Request = store.PutText(body);
            j.Messages = store.PutText(JsonSerializer.Serialize(prompt.Messages));
            j.Phase = "generating";
            return (key, body);
        });
        string reply, receipt = null;
        try
        {
            if(native!=null) (reply,receipt)=await edge.Send(native,WakeTabs);
            else reply = await provider.Generate(send.key, send.body);
        }
        catch (Exception error)
        {
            var message = error is InvalidOperationException ? error.Message : "The NovelAI request failed. Retry when ready.";
            return store.Change<object>("generation-failed", s => {
                var j = s.Job(id); j.Error = message; j.Phase = "failed"; return new {j.Id, j.Phase, j.Error};
            });
        }
        return store.Change<object>("generation-received", s => {
            var j = s.Job(id);
            Receive(s,j,reply);
            if (receipt != null) j.Note = receipt;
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
            var sample = new WritingExcerpt("The station clock struck midnight. At the ticket window,", Array.Empty<WritingBlock>(), new() {("pilot",0)});
            var req = NovelAIWriting.Prepare(XialongContext.Build(sample, s, job, ""), s);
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
            case "web-mode":
                if(s.Jobs.Any(job=>job.Phase=="generating"))throw new WritingConflict("Wait for the current generation to finish.");
                if(x.Name is not ("website" or "api"))throw new ArgumentException("Choose a generation connection.");
                if(x.Name=="website" && s.WebsiteStory==null)throw new ArgumentException("Prepare the dedicated working copy first.");
                s.WebsiteEnabled=x.Name=="website";
                s.ContextVersion++;
                return new {s.WebsiteEnabled,s.WebsiteLink};
            case "configure":
                if (x.TopK is < 1 or > 250 || x.TopP is <= 0 or > 1)
                    throw new ArgumentException("Check the Top-K and nucleus values.");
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
                else
                {
                    s.Temperature = x.Temperature; s.OutputTokens = x.OutputTokens;
                    if (x.TopK.HasValue) s.TopK = x.TopK;
                    if (x.TopP.HasValue) s.TopP = x.TopP;
                }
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
                if (page.Revision != x.Hash || page.Instructions != null && x.Blocks == null)
                    throw new WritingConflict("A newer edit is saved for this passage. Your copy is still in the editor.");
                CheckText(x.Text);
                store.SaveBlocks(page, x.Text, x.Blocks ?? Array.Empty<WritingBlock>());
                page.Text = store.PutText(x.Text); s.StoryVersion++;
                return new {hash = page.Revision, s.StoryVersion};
            case "mark":
                s.CheckVersion(x.Base);
                if (!x.Offset.HasValue) throw new ArgumentException("Place the cursor in the manuscript.");
                var marked = s.Page(x.Page);
                s.Mark = new(marked.Id, x.Base, x.Offset.Value, store.Cursor(marked, x.Offset.Value, x.BlockIndex));
                return s.Mark;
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
                j.BeforeInstructions = page.Instructions;
                j.PreviousKept = s.Jobs.LastOrDefault(other => other.Page == j.Page && other.Phase == "kept" && other.KeptAt == s.StoryVersion)?.Id;
                string text = draft;
                if (j.Offset is int at)
                {
                    var source = Original(j);
                    string before = store.Text(source.Text);
                    text = before.Insert(at, draft);
                    CheckText(text);
                    var blocks = store.Blocks(source);
                    for (int i = j.BlockIndex.Value; i < blocks.Length; i++)
                        blocks[i] = blocks[i] with { Offset = blocks[i].Offset + draft.Length };
                    store.SaveBlocks(page, text, blocks);
                    j.InsertEnd = at + draft.Length;
                }
                else if (j.Intent == "continue")
                {
                    string before = store.Text(page.Text);
                    bool space = before.Length > 0 && !char.IsWhiteSpace(before[^1]) && !char.IsWhiteSpace(draft[0])
                        && !char.IsPunctuation(draft[0]);
                    text = before + (space ? " " : "") + draft;
                }
                if (j.Offset == null && s.Pages[^1] != page && store.Text(j.BeforeKeep).EndsWith('\n') && !text.EndsWith('\n')) text += "\n";
                if (j.Intent == "revise") store.RemapInstructions(page, text);
                page.Text = store.PutText(text);
                j.Phase = "kept"; j.KeptAt = ++s.StoryVersion;
                if (action == "redo" && j.NextUndone != null) s.Job(j.NextUndone).Base = s.StoryVersion;
                break;
            case "undo-keep":
                if (j.Phase != "kept") throw new WritingConflict("This draft has not been kept.");
                s.CheckVersion(j.KeptAt);
                s.Page(j.Page).Text = j.BeforeKeep;
                s.Page(j.Page).Instructions = j.BeforeInstructions;
                j.NextUndone = s.Jobs.Find(other => other.Page == j.Page && other.Phase == "undone" && other.Base == s.StoryVersion)?.Id;
                j.Base = ++s.StoryVersion; j.Phase = j.Instant ? "undone" : "draft";
                if (j.PreviousKept != null) s.Job(j.PreviousKept).KeptAt = s.StoryVersion;
                break;
            case "redo":
                if (j.Phase != "undone") throw new WritingConflict("That insertion has already changed.");
                j.Phase = "draft"; goto case "keep";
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
        if (action=="connection") return new {link=store.ExistingLink()};
        if(action.StartsWith("web-",StringComparison.Ordinal) && action!="web-mode")
        {
            if(action is not ("web-status" or "web-cancel" or "web-resume") &&
                !store.Read(s=>s.WebsiteEnabled && s.WebsiteLink!=null && x.Name==s.WebsiteLink))
                throw new WritingConflict("Website link is inactive. Check Advanced.");
            if(action=="web-backup")
            {
                if(string.IsNullOrEmpty(x.Text) || x.Text.Length>WritingStore.MaxTextBytes)throw new ArgumentException("Check working copy size.");
                using var d=JsonDocument.Parse(x.Text);
                if(d.RootElement.ValueKind!=JsonValueKind.Array)throw new ArgumentException("Invalid working copy.");
                store.Change("website-backup",s=>{
                    var j=s.Job(x.Id);
                    if(j.Phase!="generating" || j.WebsiteBackup!=null)throw new WritingConflict("The request is no longer active.");
                    s.CheckVersion(j.Base);
                    if(j.ContextVersion!=s.ContextVersion)throw new WritingConflict("Context changed before transfer.");
                    j.WebsiteBackup=store.PutText(x.Text);return new {ok=true};
                });
            }
            if(action=="web-permit")store.Read(s=>{
                var j=s.Job(x.Id);s.CheckVersion(j.Base);
                if(j.WebsiteBackup==null || j.Phase!="generating" || j.ContextVersion!=s.ContextVersion)
                    throw new WritingConflict("The source or context changed before Send.");
                return true;
            });
            return edge.Handle(action,x,RecoverWebsite);
        }
        switch (action)
        {
            case "snapshot": return store.Read(s => Snapshot(s, x));
            case "lorebook": return store.Read(s => new {book = store.Text(s.Lorebook)});
            case "context": return store.Read(s => {
                var p = s.Page(x.Page);
                var excerpt = store.Context(s,p,x.Offset,x.BlockIndex);
                var prompt = XialongContext.Build(excerpt,s,new WritingJob {Direction=x.Direction},store.Text(s.Lorebook));
                var accepted = excerpt.Accepted[prompt.Start..];
                var blocks = excerpt.Blocks.Where(b => b.Offset >= prompt.Start).Select(b => b with {Offset=b.Offset-prompt.Start}).ToArray();
                var instructions = blocks.Select(b => b.Text).ToArray();
                var entries = prompt.Entries;
                return new {page = p.Id, s.StoryVersion, s.ContextVersion, accepted, passage = store.Text(p.Text), source = s.Source,
                    instructions, blocks, prompt.Tokens, x.Offset, x.BlockIndex,
                    provenance = store.Text(s.SourceInfo), s.Memory, s.AuthorsNote, s.LoreCount, entries};
            });
            case "response": return store.Read(s => {
                var j = s.Job(x.Id);
                return new {j.Id, j.Page, j.Base, j.Phase, j.Offset, j.BlockIndex, j.Direction, j.Lore, j.Evidence, j.Note, j.Error, currentRevision = s.StoryVersion,
                    request = store.Text(j.Request), messages = j.Messages == null ? null :
                        JsonSerializer.Deserialize<WritingMessage[]>(store.Text(j.Messages)),
                    response = store.Text(j.Raw), draft = store.Text(j.Draft)};
            });
            case "export": return store.Read(s => new {text = string.Concat(s.Pages.Select(p => store.Text(p.Text))), s.Title});
            case "generate": case "pilot":
                if (!await generation.WaitAsync(0)) throw new WritingConflict("A generation is already running.");
                try { return action == "pilot" ? await Pilot() : await Generate(x.Id); }
                finally { generation.Release(); }
            default: return store.Change(action, s => Mutate(action, s, x));
        }
    }
    private void RecoverWebsite(WritingInput x)
    {
        store.Change("late-website-receipt",s=>{
            var j=s.Job(x.Id);
            if(j.WebsiteBackup==null || j.Raw!=null || j.Phase is not ("failed" or "dismissed-failed") ||
               !s.WebsiteEnabled || s.WebsiteLink!=x.Name)throw new WritingConflict("Late receipt no longer matches.");
            Receive(s,j,x.Text);
            j.Note=x.Note+" · recovered";j.Error=null;
            j.Phase=(j.Phase=="dismissed-failed"?"dismissed-":"")+(j.ChatReview?"review":"draft");
            return true;
        });
    }
    internal async Task Handle(HttpContext ctx, string action)
    {
        var req = ctx.Request;
        if (!req.HasJsonContentType() || req.ContentLength == null || req.ContentLength > (action is "import" or "web-backup" ? 32L << 20 : 2L << 20))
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
