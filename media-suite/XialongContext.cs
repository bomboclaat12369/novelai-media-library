using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace NovelAI.MediaSuite;

internal sealed record WritingExcerpt(string Accepted, WritingBlock[] Blocks, List<(string Page,int Start)> Pages);
internal sealed record WritingMessage(string role, string content);
internal sealed record WritingPrompt(List<WritingMessage> Messages, List<ActivatedLore> Entries, int Start, List<int> Prompt)
{
    public int Tokens => Prompt.Count;
}

internal static class XialongContext
{
    internal const int BaseWindow = 28672, Maximum = BaseWindow + 8192;
    private const string SystemText = "You are Xialong (夏龍), an AI model finetuned by Anlatan. You follow the user's instructions precisely while bringing creativity, nuance, and depth to every response. Adapt your voice and style to match what the task demands.";

    // The editor sends a token array to the completions route. Keep control
    // tokens separate so a literal marker in user text stays ordinary prose.
    internal static List<int> Encode(IEnumerable<WritingMessage> messages)
    {
        var ids = new List<int> {151331, 151333}; // gMASK, sop
        foreach (var message in messages)
        {
            ids.Add(message.role switch {
                "system" => 151335, "user" => 151336, "assistant" => 151337,
                _ => throw new ArgumentException("Unexpected writing role.")
            });
            ids.Add(198);
            if (message.role == "assistant") ids.AddRange(new[]{151350,151351,198});
            ids.AddRange(WritingTokens.Encode(message.content));
            if (message.role == "user") ids.Add(151360); // /nothink
        }
        return ids;
    }

    // Normalize only the model input. The working copy and its UTF-16 offsets
    // always stay in the editor's original coordinates.
    private static List<WritingMessage> Turns(WritingExcerpt excerpt, int start, string direction)
    {
        var turns = new List<WritingMessage>();
        int at = start;
        bool previousSingle = false;
        void Add(string prose, string instruction)
        {
            bool adjacent = prose.Length == 0 || prose == "\n";
            if (at > start && prose.StartsWith('\n')) prose = prose[1..];
            if (instruction != null && prose.EndsWith('\n')) prose = prose[..^1];
            if (instruction == null) prose = prose.TrimEnd();
            if (!string.IsNullOrWhiteSpace(prose)) turns.Add(new("assistant", prose));
            if (instruction == null) return;
            bool single = !instruction.Contains('\n');
            if (adjacent && previousSingle && single)
                turns[^1] = new("user", turns[^1].content + "\n" + instruction);
            else turns.Add(new("user", instruction));
            previousSingle = single;
        }
        foreach (var block in excerpt.Blocks)
        {
            if (block.Offset < start || string.IsNullOrWhiteSpace(block.Text)) continue;
            Add(excerpt.Accepted[at..block.Offset], block.Text.ReplaceLineEndings("\n").Trim());
            at = block.Offset;
        }
        Add(excerpt.Accepted[at..], string.IsNullOrWhiteSpace(direction) ? null : direction.Trim());
        if (turns.Count == 0 || turns[^1].role != "assistant") turns.Add(new("assistant", ""));
        return turns;
    }

    private static void InsertContext(List<WritingMessage> turns, int distance, List<WritingMessage> context)
    {
        // The reference editor positions context by character depth, rounded
        // to a paragraph. Previously inserted system messages do not count.
        int remaining = distance + 1;
        for (int i = turns.Count-1; i >= 0; i--)
        {
            var turn = turns[i];
            if (turn.role == "system") continue;
            var lines = turn.content.Split('\n');
            for (int n = lines.Length-1; n >= 0; n--)
            {
                remaining -= lines[n].Length + 1;
                if (remaining > 0) continue;
                if (n > 0 && turn.role == "assistant")
                {
                    turns[i] = new("assistant", string.Join('\n', lines[..n]));
                    turns.Insert(++i, new("assistant", string.Join('\n', lines[n..])));
                }
                turns.InsertRange(i, context);
                return;
            }
        }
        turns.InsertRange(0, context);
    }

    internal static WritingPrompt Build(WritingExcerpt excerpt, WritingState state, WritingJob job,
        string book, string passage = "", string prior = "")
    {
        var guidance = new StringBuilder();
        if (!string.IsNullOrWhiteSpace(job.Lore)) guidance.Append("Continuity notes:\n").Append(job.Lore).Append('\n');
        if (job.Intent == "revise")
            guidance.Append("Rewrite the source passage. Return its complete replacement.\nSource passage to replace:\n").Append(passage).Append('\n');
        if (prior.Length != 0) guidance.Append("Unaccepted draft to revise:\n").Append(prior).Append('\n');
        string direction = guidance.Append(job.Direction).ToString().ReplaceLineEndings("\n").Trim();
        var memory = state.Memory.ReplaceLineEndings("\n").Trim();
        var note = state.AuthorsNote.ReplaceLineEndings("\n").Trim();
        int budget = BaseWindow - state.OutputTokens;
        // Station activated the key at 85,164 characters and dropped it
        // at 85,305 with 28,422 input tokens, independent of legacy Placement.
        int searchRange = 3 * budget;
        string lastSearch = null;
        List<ActivatedLore> entries = null;

        WritingPrompt At(int start)
        {
            var turns = Turns(excerpt, start, direction);
            var search = string.Join('\n', turns.Select(t => t.content));
            if (search.Length > searchRange) search = search[^searchRange..];
            if (search != lastSearch)
            {
                entries = WritingContext.Activate(book, search, memory, note);
                lastSearch = search;
            }
            string opening = "Write.";
            if (turns[0].role == "user")
            {
                opening = turns[0].content;
                turns.RemoveAt(0);
            }
            if (memory.Length != 0) opening = "Relevant persistent information:\n" + memory + "\n***\n" + opening;
            var messages = new List<WritingMessage> {new("system", SystemText), new("user", opening)};
            if (note.Length != 0) InsertContext(turns, 800, new() {new("system", note)});
            var lore = entries.Where(e => !string.IsNullOrWhiteSpace(e.Text))
                .Select(e => new WritingMessage("system", e.Text.ReplaceLineEndings("\n").Trim())).ToList();
            if (lore.Count != 0) InsertContext(turns, 8000, lore);
            messages.AddRange(turns);
            return new(messages, entries, start, Encode(messages));
        }

        // Keep the start of the previous successful window during growth.
        // A jump back, an import or overflow establishes a fresh window.
        var previous = state.Jobs.LastOrDefault(j => j.Raw != null && j.WindowPage != null && j.ContextVersion == state.ContextVersion);
        int anchor = previous == null ? -1 : excerpt.Pages.FindIndex(p => p.Page == previous.WindowPage);
        if (anchor >= 0)
        {
            int at = excerpt.Pages[anchor].Start + previous.WindowOffset;
            if (at >= 0 && at < excerpt.Accepted.Length && !char.IsLowSurrogate(excerpt.Accepted[at]))
            {
                var grown = At(at);
                if (grown.Tokens >= budget-128 && grown.Tokens <= Maximum - state.OutputTokens)
                    return Remember(grown);
            }
        }
        var prompt = At(0);
        if (prompt.Tokens <= budget) return Remember(prompt);
        // The website keeps approximately 100 tokens free when clipping a
        // long story. Reserve that margin on a fresh trim, never on a retry.
        int target = budget - 100;
        int lo = 0, hi = excerpt.Accepted.Length;
        // Search text offsets, then prefer a complete paragraph at the edge.
        // A direction at the cursor can never be dropped to fit a request.
        while (lo < hi)
        {
            int mid = lo + (hi-lo)/2;
            if (char.IsLowSurrogate(excerpt.Accepted[mid])) mid--;
            if (At(mid).Tokens <= target) hi = mid;
            else lo = mid + (char.IsHighSurrogate(excerpt.Accepted[mid]) ? 2 : 1);
        }
        int newline = lo > 0 && excerpt.Accepted[lo-1] == '\n' ? -1 : excerpt.Accepted.IndexOf('\n', lo);
        if (newline >= lo && newline-lo < 1024 && newline+1 < excerpt.Accepted.Length) lo = newline+1;
        prompt = At(lo);
        if (prompt.Tokens > budget)
            throw new ArgumentException("The writing context exceeds Xialong’s token budget. Shorten Memory, active lore or the direction.");
        return Remember(prompt);

        WritingPrompt Remember(WritingPrompt result)
        {
            var page = excerpt.Pages.Last(p => p.Start <= result.Start);
            job.WindowPage = page.Page;
            job.WindowOffset = result.Start - page.Start;
            return result;
        }
    }
}
