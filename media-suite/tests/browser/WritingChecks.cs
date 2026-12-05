using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using NovelAI.MediaSuite;

internal sealed class FixtureNovelAI : HttpMessageHandler
{
    internal const string Output = " A folded timetable rested on the sill.";
    internal int Posts;
    internal string LastRequest;
    internal bool Deny, Missing;
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken ct)
    {
        if (req.RequestUri.Host != "text.novelai.net" || req.Headers.Authorization?.Parameter != "fixture-credential") throw new Exception("Unexpected test credential or destination.");
        if (Deny) return new(HttpStatusCode.Unauthorized);
        if (req.Method == HttpMethod.Get && req.RequestUri.AbsolutePath == "/oa/v1/models")
            return new(HttpStatusCode.OK) {Content = new StringContent(Missing ? """{"data":[]}""" : """{"data":[{"id":"xialong-v1"}]}""")};
        if (req.Method != HttpMethod.Post || req.RequestUri.AbsolutePath != "/oa/v1/chat/completions") throw new Exception("Unexpected generation route.");
        LastRequest = await req.Content.ReadAsStringAsync(ct); Posts++;
        await Task.Delay(75,ct);
        var chunk = JsonSerializer.Serialize(new {choices = new[]{new {delta = new {content = Output}, finish_reason = "stop"}}});
        return new(HttpStatusCode.OK) {Content = new StringContent("data: " + chunk + "\n\ndata: [DONE]\n\n", Encoding.UTF8, "text/event-stream")};
    }
}

internal static class WritingChecks
{
    internal const string FixtureText = "The keeper wound the clock.\nThe third bell sounded.";
    internal static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private static void Check(bool ok, string message) { if (!ok) throw new Exception(message); }
    internal static NovelAIWriting Provider(FixtureNovelAI fake = null) => new(new HttpClient(fake ?? new FixtureNovelAI()));
    internal static void Seed(string profile)
    {
        var project = Path.Combine(profile, "Fixture checkout");
        var privateDir = Path.Combine(project, "novelai-story", "private");
        var seed = Path.Combine(privateDir, "writing-seed", "test-story");
        var source = Path.Combine(privateDir, "test-story");
        Directory.CreateDirectory(seed); Directory.CreateDirectory(source);
        File.WriteAllText(Path.Combine(profile,"main-workspace.txt"), project);
        var before = Encoding.UTF8.GetBytes("The keeper wound the clock.\n{private instruction}\nThe third bell sounded.");
        var raw = before.Concat(Encoding.UTF8.GetBytes("\n\nunused alternative")).ToArray();
        var reader = Encoding.UTF8.GetBytes(FixtureText);
        File.WriteAllBytes(Path.Combine(source,"source.txt"), raw);
        File.WriteAllBytes(Path.Combine(seed,"story.txt"), reader);
        File.WriteAllText(Path.Combine(seed,"source.json"), JsonSerializer.Serialize(new {source_id="test-story", source_file="source.txt",
            source_sha256=Digest(raw), reader_file="story.txt", reader_bytes=reader.Length, reader_sha256=Digest(reader),
            canonical_boundary=new {utf8_end_exclusive=before.Length,canonical_prefix_sha256=Digest(before)}}));
        File.WriteAllText(Path.Combine(seed,"memory.txt"), "The keeper wears blue.");
        File.WriteAllText(Path.Combine(seed,"authors-note.txt"), "Use short sentences.");
        File.WriteAllText(Path.Combine(seed,"lorebook.lorebook"), """{"entries":[{"id":"bell","displayName":"Clock","keys":["bell"],"text":"The tower has three bells.","enabled":true},{"id":"closed","keys":["bell"],"text":"disabled lore","enabled":false}]}""");
        File.WriteAllText(Path.Combine(seed,"generation.preset"), """{"model":"xialong-v1","name":"Fixture preset","parameters":{"temperature":1,"max_length":250,"top_k":250,"top_p":0.95,"min_p":0,"order":[{"id":"temperature","enabled":true},{"id":"top_k","enabled":true},{"id":"top_p","enabled":true},{"id":"min_p","enabled":false}]}}""");
    }
    private static async Task<JsonElement> Call(WritingDesk desk, string action, WritingInput x = null) =>
        JsonSerializer.SerializeToElement(await desk.Execute(action,x ?? new()), WritingStore.Json);
    private static async Task Fails<T>(Func<Task<JsonElement>> action) where T : Exception
    {
        try { await action(); } catch (T) { return; }
        throw new Exception("Expected " + typeof(T).Name);
    }
    internal static async Task Run()
    {
        var temp = Directory.CreateTempSubdirectory("MediaSuiteWriting-");
        try
        {
            var profile = temp.FullName;
            Seed(profile);
            var fake = new FixtureNovelAI();
            var desk = new WritingDesk(profile, Provider(fake));
            var first = await Call(desk,"snapshot");
            string page = first.GetProperty("page").GetString();
            Check(first.GetProperty("text").GetString() == FixtureText && !first.GetProperty("configured").GetBoolean(), "Audited seed or setup");
            var plan = new WritingInput {Id=Guid.NewGuid().ToString("N"), Page=page, Base=1, Direction="A ticket arrives.", ChatReview=true};
            await Call(desk,"plan",plan);
            await Fails<ArgumentException>(() => Call(desk,"generate",plan));
            await Call(desk,"configure",new() {Token="fixture-credential",Temperature=1,OutputTokens=250});
            var gen = Call(desk,"generate",plan);
            await Fails<WritingConflict>(() => Call(desk,"generate",plan));
            var reply = await gen;
            Check(reply.GetProperty("phase").GetString() == "review" && fake.Posts == 1, "Explicit single generation");
            var body = JsonDocument.Parse(fake.LastRequest).RootElement;
            var prompt = body.GetProperty("messages")[1].GetProperty("content").GetString();
            Check(body.GetProperty("top_k").GetInt32()==250 && body.GetProperty("top_p").GetDouble()==.95 && !body.TryGetProperty("min_p",out _)
                && body.GetProperty("max_tokens").GetInt32()==250 && body.GetProperty("temperature").GetDouble()==1, "Exported sampler settings");
            Check(new[]{"The tower has three bells.","The keeper wears blue.","Use short sentences.","A ticket arrives."}.All(prompt.Contains)
                && !new[]{"unused alternative","disabled lore","private instruction"}.Any(prompt.Contains), "Private context activation");
            var hidden = await Call(desk,"snapshot");
            Check(hidden.GetProperty("jobs")[0].GetProperty("text").ValueKind==JsonValueKind.Null, "Chat review boundary");
            await Call(desk,"save",new(){Page=page,Hash=first.GetProperty("hash").GetString(),Text=FixtureText+" A key turned."});
            var delivered=await Call(desk,"deliver",new(){Id=plan.Id,Note="Checked the bells."});
            await Fails<WritingConflict>(()=>Call(desk,"keep",new(){Id=plan.Id,Hash=delivered.GetProperty("hash").GetString()}));
            var retry=new WritingInput{Id=Guid.NewGuid().ToString("N"),Page=page,Base=2,Parent=plan.Id,Direction="Try a different timetable."};
            await Call(desk,"plan",retry); await Call(desk,"generate",retry);
            await Call(desk,"deliver",retry);
            var changed=await Call(desk,"save-draft",new(){Id=retry.Id,Hash=delivered.GetProperty("hash").GetString(),Text=" A ticket fluttered."});
            await Call(desk,"keep",new(){Id=retry.Id,Hash=changed.GetProperty("hash").GetString()});
            desk = new WritingDesk(profile,Provider(fake));
            Check((await Call(desk,"export")).GetProperty("text").GetString().EndsWith("A key turned. A ticket fluttered."), "Reopen accepted and manual edits");
            Check((await Call(desk,"response",retry)).GetProperty("response").GetString()==FixtureNovelAI.Output,"Immutable provider output");
            await Call(desk,"undo-keep",retry);
            await Call(desk,"dismiss",retry); await Call(desk,"restore-draft",retry);
            var imported=await Call(desk,"import",new(){Name="Second.txt",Base=4,Text="A new day.\r\n{private\r\ninstructions}\r\nThe door opens.\r\n\r\nproposed ending",LastLine=4});
            string importedText=(await Call(desk,"export")).GetProperty("text").GetString();
            Check(importedText=="A new day.\n\nThe door opens.", "TXT endpoint and multiline instruction filtering");
            await Call(desk,"restore-import",new(){Base=5});
            Check((await Call(desk,"export")).GetProperty("text").GetString()==FixtureText+" A key turned.", "Import recovery");
            fake.Missing=true;
            var next=new WritingInput{Id=Guid.NewGuid().ToString("N"),Page=page,Base=6};
            await Call(desk,"plan",next);
            Check((await Call(desk,"generate",next)).GetProperty("error").GetString().Contains("did not list Xialong"),"Missing Xialong");
            fake.Missing=false; fake.Deny=true;
            next.Id=Guid.NewGuid().ToString("N"); await Call(desk,"plan",next);
            Check((await Call(desk,"generate",next)).GetProperty("error").GetString().Contains("rejected the token"),"Invalid credential");
            fake.Deny=false; await Call(desk,"pilot");
            Check(fake.LastRequest.Contains("station clock") && !fake.LastRequest.Contains("keeper") && !fake.LastRequest.Contains("tower"),"Isolated pilot");
            Check(!Encoding.UTF8.GetString(File.ReadAllBytes(Path.Combine(profile,"writing","novelai.dpapi"))).Contains("fixture-credential"),"DPAPI token");
            Console.WriteLine("Passed writing source, preset, lore, private setup, provider, concurrency, review, stale draft, edit, keep, undo, import, reopen and pilot checks.");
        }
        finally { temp.Delete(true); }
    }
    internal static async Task VerifySeed(string workspace, string profile)
    {
        if (Directory.Exists(profile)) throw new ArgumentException("Use a new disposable profile.");
        Directory.CreateDirectory(profile);
        File.WriteAllText(Path.Combine(profile,"main-workspace.txt"), Path.GetFullPath(workspace));
        var desk = new WritingDesk(profile, Provider());
        var first = await Call(desk,"snapshot");
        var accepted = (await Call(desk,"export")).GetProperty("text").GetString();
        var src = Directory.GetFiles(Path.Combine(workspace,"novelai-story","private","writing-seed"), "source.json", SearchOption.AllDirectories).Single();
        var expected = JsonDocument.Parse(File.ReadAllBytes(src)).RootElement.GetProperty("reader_sha256").GetString();
        Check(Digest(Encoding.UTF8.GetBytes(accepted))==expected && !(first.GetProperty("configured").GetBoolean()), "Initial private reader fingerprint");
        var context=await Call(desk,"context");
        Console.WriteLine($"Verified private first-open import, {Encoding.UTF8.GetByteCount(accepted)} reader bytes, {first.GetProperty("pages").GetArrayLength()} passages, {context.GetProperty("loreCount")} lore entries, {first.GetProperty("outputTokens")} output tokens. No provider request.");
    }
}
