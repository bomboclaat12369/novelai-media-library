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
        if (req.Method != HttpMethod.Post || req.RequestUri.AbsolutePath != "/oa/v1/completions") throw new Exception("Unexpected generation route.");
        LastRequest = await req.Content.ReadAsStringAsync(ct); Posts++;
        await Task.Delay(75,ct);
        var chunk = JsonSerializer.Serialize(new {choices = new[]{new {text = Output, finish_reason = "stop"}}});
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
        CheckXialong();
        var temp = Directory.CreateTempSubdirectory("MediaSuiteWriting-");
        try
        {
            var profile = temp.FullName;
            CheckPageBoundary(Path.Combine(profile,"cross-page"));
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
            var messages = (await Call(desk,"response",plan)).GetProperty("messages").Deserialize<WritingMessage[]>();
            var prompt = string.Join("\n",messages.Select(m => m.content));
            Check(XialongContext.Encode(messages).SequenceEqual(body.GetProperty("prompt").Deserialize<int[]>()) &&
                body.GetProperty("logprobs").GetInt32()==10 && body.GetProperty("stream").GetBoolean() &&
                body.GetProperty("stop").GetArrayLength()==0 && body.GetProperty("logit_bias").EnumerateObject().Count()==4,
                "Tokenized provider payload and evidence");
            Check(body.GetProperty("top_k").GetInt32()==250 && body.GetProperty("top_p").GetDouble()==.95 && !body.TryGetProperty("min_p",out _)
                && body.GetProperty("max_tokens").GetInt32()==250 && body.GetProperty("temperature").GetDouble()==1, "Exported sampler settings");
            Check(new[]{"The tower has three bells.","The keeper wears blue.","Use short sentences.","A ticket arrives."}.All(prompt.Contains)
                && !new[]{"unused alternative","disabled lore","private instruction","Accepted story:"}.Any(prompt.Contains), "Private context activation");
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
            var pilot = XialongContext.Build(new("The station clock struck midnight. At the ticket window,",Array.Empty<WritingBlock>(),new(){("pilot",0)}),
                new WritingState(),new WritingJob(),"");
            Check(JsonDocument.Parse(fake.LastRequest).RootElement.GetProperty("prompt").Deserialize<int[]>().SequenceEqual(pilot.Prompt),"Isolated pilot");
            await CheckInline(desk, fake, page);
            Check(!Encoding.UTF8.GetString(File.ReadAllBytes(Path.Combine(profile,"writing","novelai.dpapi"))).Contains("fixture-credential"),"DPAPI token");
            Console.WriteLine("Passed writing source, preset, lore, private setup, provider, concurrency, review, stale draft, edit, keep, undo, import, reopen and pilot checks.");
        }
        finally { temp.Delete(true); }
    }
    private static void CheckPageBoundary(string profile)
    {
        var store = new WritingStore(profile);
        store.Change("fixture",s => {
            var first = s.Page(null);
            const string start = "The train approached.\n";
            first.Text = store.PutText(start);
            store.SaveBlocks(first,start,new[]{new WritingBlock(start.Length,"Sound the whistle.")});
            string middle = string.Concat(Enumerable.Repeat("The train slowed. ",420));
            var last = new WritingPage {Text=store.PutText(middle+"Do not include this.")};
            s.Pages.Add(last);
            var excerpt=store.Context(s,last,middle.Length,0);
            var p=XialongContext.Build(excerpt,s,new WritingJob(),"");
            Check(p.Messages.Count==5 && p.Messages[2].content==start.TrimEnd() &&
                p.Messages[3]==new WritingMessage("user","Sound the whistle.") &&
                p.Messages[4].content==middle.TrimEnd(), "Cross-page direction or cursor suffix");
            return true;
        });
    }
    private static void CheckXialong()
    {
        Check(WritingTokens.Encode("Mara folded her ticket. A bell rang.🌙").SequenceEqual(
            new[]{44,5059,46745,1059,11721,13,362,28319,41862,13,9281,234,247}), "Website tokenizer reference");
        const string station = "The station clock struck six.\nMara folded her ticket.\nThe platform was empty.\nA bell rang.";
        var state = new WritingState { OutputTokens=250 };
        var job = new WritingJob();
        string book = "";
        WritingPrompt Build(string text, params WritingBlock[] blocks) =>
            XialongContext.Build(new(text,blocks,new(){("station",0)}),state,job,book);
        static string[] Roles(WritingPrompt p) => p.Messages.Skip(1).Select(m => m.role + ":" + m.content).ToArray();
        var ordinary = Build(station);
        Check(ordinary.Prompt.Take(4).SequenceEqual(new[]{151331,151333,151335,198}) &&
            ordinary.Prompt.Skip(57).Take(10).SequenceEqual(new[]{151336,198,WritingTokens.Encode("Write")[0],13,151360,151337,198,151350,151351,198}),
            "Xialong role markers and no-think controls");
        Check(ordinary.Tokens==88 && ordinary.Messages[0].role=="system" && ordinary.Messages[0].content.Length==223 &&
            Roles(ordinary).SequenceEqual(new[]{"user:Write.","assistant:"+station}), "Website ordinary continuation");
        var rain = new WritingBlock(station.Length,"Describe the rain.");
        Check(Roles(Build(station,rain)).SequenceEqual(new[]{"user:Write.","assistant:"+station,"user:Describe the rain.","assistant:"}),"Fresh direction");
        Check(Roles(Build(station+"Rain fell.",rain,new(station.Length,"Quietly."))).SequenceEqual(
            new[]{"user:Write.","assistant:"+station,"user:Describe the rain.\nQuietly.","assistant:Rain fell."}),"Adjacent blocks");
        Check(Roles(Build(station+"Rain fell.",rain,new(station.Length,"Two\nlines."))).SequenceEqual(
            new[]{"user:Write.","assistant:"+station,"user:Describe the rain.","user:Two\nlines.","assistant:Rain fell."}),"Multiline block");
        state.Memory="The crossing is closed.";
        state.AuthorsNote="Quiet voices.";
        book="""{"entries":[{"keys":["signal"],"text":"The lamp is green.","searchRange":1000}]}""";
        var first = Build("A bell rang.",new WritingBlock(0,"Mention the signal."));
        Check(Roles(first).SequenceEqual(new[]{"user:Relevant persistent information:\nThe crossing is closed.\n***\nMention the signal.",
            "system:The lamp is green.","system:Quiet voices.","assistant:A bell rang."}), "Opening direction and memory");
        Check(Build("The signalling stopped.").Entries.Count==0,"Lorebook word boundary");
        var old = Build("The signal.\n"+string.Concat(Enumerable.Repeat("The train slowed. ",420)),new WritingBlock(12,"Wait."));
        Check(old.Entries.Count==1 && Roles(old).Contains("user:Wait."),"Earlier direction and distant key");
        string line="The train slowed. A bell rang. The gates shut.\n";
        string large = string.Concat(Enumerable.Repeat(line,3000));
        var full = Build(large);
        Check(full.Tokens==28312 && full.Messages[^1].content.Length==845 &&
            full.Messages[^2].content=="Quiet voices." && full.Messages[^3].content.Length==109697,
            "Long website reference and note boundary");
        var dense = Build(string.Concat(Enumerable.Repeat("A. B. C. D.\n",100)));
        Check(dense.Messages[^1].content.Length==803,"Note depth follows characters");
        var far = Build("The signal flashed.\n"+string.Concat(Enumerable.Repeat(line,1812)));
        Check(far.Entries.Count==1 && far.Messages[^4].content=="The lamp is green." && far.Messages[^3].content.Length==7190,
            "Long Lorebook placement");
        Check(Build("The signal flashed.\n"+string.Concat(Enumerable.Repeat(line,1815))).Entries.Count==0,"Distant lore cutoff");
        state.Memory=state.AuthorsNote=book="";
        var initial=Build(large);
        Check(initial.Start>0 && initial.Tokens is > 28000 and <= 28422 && initial.Messages[^1].content.Length>24000,"Token budget");
        job.Raw="received"; state.Jobs.Add(job); job=new();
        var grown=Build(large+string.Concat(Enumerable.Repeat(line,100)));
        Check(grown.Start==initial.Start && grown.Tokens>28422 && grown.Tokens<=36614,"Rollover growth");
        var trimmed=Build(large+string.Concat(Enumerable.Repeat(line,1000)));
        Check(trimmed.Start>initial.Start && trimmed.Tokens<=28422,"Rollover restart");
        Console.WriteLine("Passed Xialong reference tokens, roles, Memory, note, Lorebook, instructions and rollover.");
    }
    private static async Task CheckInline(WritingDesk desk, FixtureNovelAI fake, string page)
    {
        const string text = "At dawn 🌙 the bell rang.";
        int at = text.IndexOf(" the", StringComparison.Ordinal);
        var before = await Call(desk, "snapshot");
        var save = new WritingInput {Page=page, Hash=before.GetProperty("hash").GetString(), Text=text,
            Blocks=new[] {new WritingBlock(at,"Show the platform."), new WritingBlock(at,"Future direction.")}};
        var saved = await Call(desk, "save", save);
        var plan = new WritingInput {Page=page, Id=Guid.NewGuid().ToString("N"), Base=saved.GetProperty("storyVersion").GetInt32(),
            Offset=at-1, BlockIndex=0, Instant=true};
        await Fails<ArgumentException>(() => Call(desk,"plan",plan));
        plan.Offset = at; plan.BlockIndex = 1;
        await Call(desk,"plan",plan);
        await Call(desk,"generate",plan);
        var sent = (await Call(desk,"response",plan)).GetProperty("messages").GetRawText();
        Check(sent.Contains("Show the platform.") && !sent.Contains("Future direction.")
            && !sent.Contains("three bells") && !sent.Contains("the bell rang"), "Inline context leaked text beyond cursor");
        plan.Hash = Digest(Encoding.UTF8.GetBytes(FixtureNovelAI.Output));
        await Call(desk,"keep",plan);
        var kept = await Call(desk,"snapshot");
        Check(kept.GetProperty("text").GetString()==text.Insert(at,FixtureNovelAI.Output)
            && kept.GetProperty("blocks")[1].GetProperty("offset").GetInt32()==at+FixtureNovelAI.Output.Length, "Inline splice");
        var request = fake.LastRequest;
        var again = new WritingInput {Id=Guid.NewGuid().ToString("N"),Page=page,Parent=plan.Id,Instant=true,
            Base=kept.GetProperty("storyVersion").GetInt32(),Offset=at,BlockIndex=1};
        await Call(desk,"plan",again);
        await Call(desk,"generate",again);
        Check(fake.LastRequest==request,"Retry changed the original cursor request");
        await Call(desk,"undo-keep",plan);
        var undo = await Call(desk,"snapshot");
        Check(undo.GetProperty("hash").GetString()==saved.GetProperty("hash").GetString(), "Undo changed instruction positions");
        plan.Id=Guid.NewGuid().ToString("N"); plan.Base=undo.GetProperty("storyVersion").GetInt32();
        await Call(desk,"plan",plan);
        var generation = Call(desk,"generate",plan);
        save.Hash = saved.GetProperty("hash").GetString();
        save.Blocks[0]=new(at,"A later edit.");
        await Call(desk,"save",save);
        await Fails<WritingConflict>(() => Call(desk,"save",save));
        await generation;
        await Fails<WritingConflict>(() => Call(desk,"keep",plan));
        Check((await Call(desk,"export")).GetProperty("text").GetString()==text, "Edit during inline generation");
        Console.WriteLine("Passed cursor boundaries, instruction ordering, exact splice, Undo and concurrent direction changes.");
    }
    internal static async Task VerifySeed(string workspace, string profile)
    {
        if (Directory.Exists(profile)) throw new ArgumentException("Use a new disposable profile.");
        Directory.CreateDirectory(profile);
        File.WriteAllText(Path.Combine(profile,"main-workspace.txt"), Path.GetFullPath(workspace));
        var desk = new WritingDesk(profile, Provider());
        var first = await Call(desk,"snapshot");
        var store = new WritingStore(profile);
        store.Change("simulate-pre-instruction-editor", s => {
            foreach (var page in s.Pages) page.Instructions = null;
            s.InstructionsLoaded = false; return true;
        });
        desk = new WritingDesk(profile, Provider());
        first = await Call(desk,"snapshot");
        var accepted = (await Call(desk,"export")).GetProperty("text").GetString();
        var src = Directory.GetFiles(Path.Combine(workspace,"novelai-story","private","writing-seed"), "source.json", SearchOption.AllDirectories).Single();
        var receipt = JsonDocument.Parse(File.ReadAllBytes(src)).RootElement;
        var expected = receipt.GetProperty("reader_sha256").GetString();
        Check(Digest(Encoding.UTF8.GetBytes(accepted))==expected && !(first.GetProperty("configured").GetBoolean()), "Initial private reader fingerprint");
        var context=await Call(desk,"context");
        var count = 0;
        foreach (var page in first.GetProperty("pages").EnumerateArray())
        {
            var snapshot = await Call(desk, "snapshot", new() { Page = page.GetString() });
            count += snapshot.GetProperty("blocks").GetArrayLength();
        }
        Check(count == receipt.GetProperty("removed_instruction_blocks").GetInt32(), "Restored instruction count");
        var afterRestart = await Call(new WritingDesk(profile, Provider()), "snapshot");
        Check(afterRestart.GetProperty("version").GetInt32()==first.GetProperty("version").GetInt32(), "Repeated migration");
        Console.WriteLine($"Restored {count} private instruction boxes outside accepted prose.");
        Console.WriteLine($"Verified private first-open import, {Encoding.UTF8.GetByteCount(accepted)} reader bytes, {first.GetProperty("pages").GetArrayLength()} passages, {context.GetProperty("loreCount")} lore entries, {first.GetProperty("outputTokens")} output tokens. No provider request.");
    }
}
