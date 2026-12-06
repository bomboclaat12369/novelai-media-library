using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Text.RegularExpressions;

namespace NovelAI.MediaSuite;

// Xialong uses the GLM-4.6 byte-level BPE. Keep the vocabulary local and
// lazy-load it only when Writing needs a context. No story text is cached.
internal static class WritingTokens
{
    private static readonly Regex Pieces = new(
        @"(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+",
        RegexOptions.CultureInvariant | RegexOptions.Compiled);
    private static readonly Lazy<Dictionary<string,int>> Ranks = new(ReadVocabulary);

    private static Dictionary<string,int> ReadVocabulary()
    {
        using var file = typeof(WritingTokens).Assembly.GetManifestResourceStream("glm46.gz");
        using var stream = new GZipStream(file, CompressionMode.Decompress);
        using var reader = new BinaryReader(stream);
        var table = new Dictionary<string,int>(151329, StringComparer.Ordinal);
        for (int i = 0; i < 151329; i++)
            table.Add(Encoding.Latin1.GetString(reader.ReadBytes(reader.ReadUInt16())), i);
        return table;
    }

    internal static int Count(string text) => Encode(text).Count;
    internal static List<int> Encode(string text)
    {
        var result = new List<int>();
        var table = Ranks.Value;
        foreach (var part in Pieces.EnumerateMatches(text))
        {
            var bytes = Encoding.Latin1.GetString(Encoding.UTF8.GetBytes(text.Substring(part.Index, part.Length)));
            if (table.TryGetValue(bytes, out int rank)) result.Add(rank);
            else Merge(bytes, table, result);
        }
        return result;
    }

    private static void Merge(string bytes, Dictionary<string,int> table, List<int> output)
    {
        // Queue adjacent pairs in rank order, breaking ties from left to right.
        // Obsolete pairs are discarded when either neighbour has changed.
        int n = bytes.Length;
        var next = new int[n+1];
        var prev = new int[n+1];
        var queue = new PriorityQueue<(int Start,int Mid,int End),(int Rank,int Index)>();
        void Offer(int start)
        {
            if (start < 0 || next[start] >= n) return;
            int mid = next[start], end = next[mid];
            if (end-start <= 512 && table.TryGetValue(bytes[start..end], out int rank))
                queue.Enqueue((start,mid,end), (rank,start));
        }
        for (int i = 0; i <= n; i++) { next[i] = i+1; prev[i] = i-1; }
        for (int i = 0; i < n-1; i++) Offer(i);
        while (queue.TryDequeue(out var p, out _))
        {
            if (next[p.Start] != p.Mid || next[p.Mid] != p.End) continue;
            next[p.Start] = p.End;
            next[p.Mid] = -1;
            prev[p.End] = p.Start;
            Offer(prev[p.Start]);
            Offer(p.Start);
        }
        for (int i = 0; i < n; i = next[i]) output.Add(table[bytes[i..next[i]]]);
    }
}
