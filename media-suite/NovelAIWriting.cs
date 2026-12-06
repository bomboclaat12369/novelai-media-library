using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace NovelAI.MediaSuite;

internal sealed class NovelAIWriting
{
    internal const string Model = "xialong-v1";
    private static readonly Uri Api = new("https://text.novelai.net/oa/v1/");
    private static readonly HttpClient Client = new(new HttpClientHandler {AllowAutoRedirect = false});
    private readonly HttpClient http;
    internal NovelAIWriting(HttpClient http = null) { this.http = http ?? Client; }

    internal static string Prepare(string context, string passage, WritingJob job, string priorDraft, WritingState s, List<ActivatedLore> entries, string[] directions = null)
    {
        string instruction = job.Intent == "revise" ? "Rewrite the source passage. Return its complete replacement." :
            "Continue immediately from the end of the accepted text. Return only the new prose.";
        var input = new StringBuilder();
        if (s.Memory.Length != 0) input.AppendLine("Story memory:").AppendLine(s.Memory).AppendLine();
        foreach (var entry in entries) input.AppendLine("Lorebook: " + entry.Name).AppendLine(entry.Text).AppendLine();
        if (job.Lore.Length != 0) input.AppendLine("Continuity notes:").AppendLine(job.Lore).AppendLine();
        input.AppendLine("Accepted story:").AppendLine(context);
        if (directions?.Length > 0) input.AppendLine().AppendLine("Recent author instructions, in order:").AppendJoin('\n', directions).AppendLine();
        if (job.Intent == "revise") input.AppendLine().AppendLine("Source passage to replace:").AppendLine(passage);
        if (priorDraft.Length != 0) input.AppendLine().AppendLine("Unaccepted draft to revise:").AppendLine(priorDraft);
        if (job.Direction.Length != 0) input.AppendLine().AppendLine("Author's direction:").AppendLine(job.Direction);
        if (s.AuthorsNote.Length != 0) input.AppendLine().AppendLine("Author's note:").AppendLine(s.AuthorsNote);
        input.AppendLine().Append(instruction);
        var body = new Dictionary<string,object> {
            ["model"] = Model, ["stream"] = true, ["max_tokens"] = s.OutputTokens, ["temperature"] = s.Temperature,
            ["presence_penalty"] = s.PresencePenalty, ["frequency_penalty"] = s.FrequencyPenalty,
            ["messages"] = new[] {
                new {role = "system", content = "Write fiction in the voice, perspective and tense of the accepted story. Return manuscript prose only."},
                new {role = "user", content = input.ToString()}
            }
        };
        if (s.TopK.HasValue) body["top_k"] = s.TopK.Value;
        if (s.TopP.HasValue) body["top_p"] = s.TopP.Value;
        if (s.MinP.HasValue) body["min_p"] = s.MinP.Value;
        return JsonSerializer.Serialize(body);
    }

    private async Task<HttpResponseMessage> Send(HttpMethod method, string path, string credential, string body, CancellationToken token)
    {
        using var request = new HttpRequestMessage(method, new Uri(Api, path));
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", credential);
        if (body != null) request.Content = new StringContent(body, Encoding.UTF8, "application/json");
        var response = await http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, token);
        if (response.IsSuccessStatusCode) return response;
        var status = response.StatusCode;
        response.Dispose();
        throw new InvalidOperationException(status switch {
            HttpStatusCode.Unauthorized => "NovelAI rejected the token. Update it in Writing settings.",
            HttpStatusCode.Forbidden => "This NovelAI account cannot use Xialong. Check the subscription in NovelAI.",
            HttpStatusCode.TooManyRequests => "NovelAI is rate limiting this account. Retry later.",
            HttpStatusCode.BadRequest => "NovelAI declined the generation settings or context. Review the plan and output length.",
            _ => $"NovelAI returned HTTP {(int)status}. Retry when ready."
        });
    }
    internal async Task<string> Generate(string credential, string body)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        var token = timeout.Token;
        try
        {
            using var listing = await Send(HttpMethod.Get, "models", credential, null, token);
            using var models = JsonDocument.Parse(await listing.Content.ReadAsStringAsync(token));
            if (!models.RootElement.GetProperty("data").EnumerateArray().Any(m => m.GetProperty("id").GetString() == Model))
                throw new InvalidOperationException("NovelAI did not list Xialong for this account. Check model access in NovelAI.");
            using var reply = await Send(HttpMethod.Post, "chat/completions", credential, body, token);
            using var stream = await reply.Content.ReadAsStreamAsync(token);
            using var reader = new StreamReader(stream, Encoding.UTF8);
            var prose = new StringBuilder();
            bool complete = false;
            while (await reader.ReadLineAsync(token) is string line)
            {
                if (!line.StartsWith("data:", StringComparison.Ordinal)) continue;
                string data = line[5..].Trim();
                if (data == "[DONE]") { complete = true; break; }
                using var chunk = JsonDocument.Parse(data);
                var choices = chunk.RootElement.GetProperty("choices");
                if (choices.GetArrayLength() == 0) continue;
                var choice = choices[0];
                if (choice.TryGetProperty("delta", out var delta) && delta.TryGetProperty("content", out var content))
                    prose.Append(content.GetString());
                if (choice.TryGetProperty("finish_reason", out var reason) && reason.ValueKind == JsonValueKind.String) complete = true;
                if (prose.Length > 100000) throw new InvalidOperationException("NovelAI returned an unusually large draft.");
            }
            if (!complete || string.IsNullOrWhiteSpace(prose.ToString()))
                throw new InvalidOperationException("NovelAI returned an incomplete or empty draft. Retry when ready.");
            return prose.ToString();
        }
        catch (OperationCanceledException) { throw new InvalidOperationException("The NovelAI request timed out. Retry when ready."); }
        catch (HttpRequestException) { throw new InvalidOperationException("Could not reach NovelAI. Check the connection and retry."); }
        catch (Exception e) when (e is JsonException or KeyNotFoundException or IOException)
        { throw new InvalidOperationException("NovelAI returned an unreadable response. Retry when ready."); }
    }
}
