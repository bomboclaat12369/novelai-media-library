using System;
using System.Threading.Tasks;

namespace NovelAI.MediaSuite;

// A tab can claim a queued job once. Reconnection never replays a transfer or
// a generation. The immutable writing journal owns the plan and result.
internal sealed record WebsiteRow(string Text,string Source);
internal sealed record WebsiteRequest(string Id, WebsiteRow[] Rows, string RetryOf, bool ReplaceChanged=false)
{
    internal static WebsiteRequest Create(WritingStore store,WritingState s,WritingJob job,WritingPage page,string retry)
    {
        var excerpt=store.Context(s,page,job.Offset,job.BlockIndex);
        var rows=new System.Collections.Generic.List<WebsiteRow>();
        void Prose(string value,bool followedByBlock)
        {
            if(rows.Count!=0 && rows[^1].Source=="instruction" && value.StartsWith('\n'))value=value[1..];
            if(value.Length==0)return;
            var lines=value.Split('\n');
            int count=lines.Length-(followedByBlock && value.EndsWith('\n')?1:0);
            for(int i=0;i<count;i++)rows.Add(new(lines[i],"story"));
        }
        int at=0;
        foreach(var block in excerpt.Blocks)
        {
            Prose(excerpt.Accepted[at..block.Offset],true);
            if(!string.IsNullOrWhiteSpace(block.Text))rows.Add(new(block.Text.ReplaceLineEndings(" "),"instruction"));
            at=block.Offset;
        }
        string direction=job.Direction.Trim();
        if(direction.StartsWith('{') && direction.EndsWith('}'))direction=direction[1..^1].Trim();
        Prose(excerpt.Accepted[at..],direction.Length!=0);
        if(direction.Length!=0)rows.Add(new(direction.ReplaceLineEndings(" "),"instruction"));
        if(rows.Count==0)throw new ArgumentException("Add prose or an instruction before the cursor.");
        return new(job.Id,rows.ToArray(),retry);
    }
}
internal sealed class WebsiteSession
{
    private readonly object gate=new();
    private string owner, phase="offline", note="Open your linked NovelAI story in Edge.";
    private DateTime seen;
    private WebsiteRequest job;
    private TaskCompletionSource<(string,string)> completion;
    private bool cancelled, replaceChanged;
    private bool Online => DateTime.UtcNow-seen < TimeSpan.FromSeconds(18);
    private static InvalidOperationException Error(string message) => new(message);
    private void Fail(string message)
    {
        phase="paused"; note=message;
        completion?.TrySetException(Error(message));
        completion=null; job=null;
    }
    internal async Task<(string Text,string Receipt)> Send(WebsiteRequest next)
    {
        Task<(string,string)> pending;
        lock(gate)
        {
            if(job!=null || !Online || phase!="ready")throw Error("Website unavailable. Check the link in Advanced. No API request was made.");
            job=next with {ReplaceChanged=replaceChanged}; replaceChanged=false; cancelled=false;
            completion=new(TaskCreationOptions.RunContinuationsAsynchronously);
            pending=completion.Task;phase="queued";note="Waiting for the linked editor…";
        }
        try {return await pending.WaitAsync(TimeSpan.FromSeconds(115));}
        catch(TimeoutException)
        {
            lock(gate)if(job?.Id==next.Id)Fail("Website timed out. Inspect the linked story before retrying. No automatic resend.");
            throw Error("Website timed out. No automatic resend.");
        }
    }
    internal object Handle(string action,WritingInput x)
    {
        lock(gate)
        {
            object Status()=>new {online=Online,phase=Online?phase:"offline",active=job!=null,
                note=Online?note:"Open your linked story and Writing in the same Edge profile."};
            if(action=="web-status")return Status();
            if(action=="web-resume")
            {
                if(!Online || job!=null)throw Error("Check the website connection first.");
                replaceChanged=x.Name=="replace";
                phase="ready";note=replaceChanged?"Next Send will back up and replace the changed duplicate.":"Ready. Nothing was resent.";
                return Status();
            }
            if(action=="web-cancel")
            {
                if(job!=null)
                {
                    cancelled=true;
                    if(phase=="queued")Fail("Cancelled before transfer.");
                    else note="Stopping. Partial text will be withheld.";
                }
                return Status();
            }
            if(!Guid.TryParse(x.Token,out _))throw Error("Reconnect the linked Edge tabs.");
            if(action=="web-connect")
            {
                if(owner!=x.Token && phase=="queued")Fail("Writing reconnected before transfer. Send again when ready.");
                if(job!=null)throw Error("A request is pending. Reconnect after it finishes.");
                replaceChanged=false;
                owner=x.Token; seen=DateTime.UtcNow; phase="ready"; note="Connected to NovelAI in Edge.";
                return Status();
            }
            if(owner!=x.Token)throw Error("Reconnect this Writing tab.");
            seen=DateTime.UtcNow;
            if(action=="web-poll")
            {
                if(phase=="queued")
                {
                    phase="claimed";note="Checking the story and insertion point…";
                    return job;
                }
                return new {cancel=cancelled?job?.Id:null};
            }
            if(action=="web-disconnect")
            {
                Fail("Website disconnected. Inspect the story before sending again.");owner=null;seen=default;
                return Status();
            }
            if(job==null || job.Id!=x.Id)throw Error("Expired website request.");
            if(action=="web-backup")
            {
                if(phase!="claimed" || cancelled)throw Error("The transfer was cancelled or expired.");
                phase="backed-up";return new {ok=true};
            }
            if(action=="web-permit")
            {
                if(phase!="backed-up" || cancelled)throw Error("Missing backup, cancelled or previously sent.");
                phase="sent";note="Waiting for NovelAI to finish…";return new {ok=true};
            }
            if(action=="web-fail")
            {
                Fail(string.IsNullOrWhiteSpace(x.Note)?"Website stopped. No automatic resend.":x.Note[..Math.Min(220,x.Note.Length)]);
                return Status();
            }
            if(action!="web-result")throw Error("Unknown website operation.");
            if(phase!="sent" || cancelled || string.IsNullOrWhiteSpace(x.Text) || x.Text.Length>30000 ||
                string.IsNullOrEmpty(x.Note) || x.Note.Length>200)
            {Fail("No verified completion. Partial text withheld.");return Status();}
            note=x.Note;phase="ready";
            completion.SetResult((x.Text,note));completion=null;job=null;
            return Status();
        }
    }
}
