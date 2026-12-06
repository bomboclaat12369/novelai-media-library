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
        // Rebuild from the original insertion point on each step. Previous
        // planning instructions and the untouched suffix stay out of the prompt.
        Prose(excerpt.Accepted[at..]+store.Text(job.Carry),direction.Length!=0);
        if(direction.Length!=0)rows.Add(new(direction.ReplaceLineEndings(" "),"instruction"));
        if(rows.Count==0)throw new ArgumentException("Add prose or an instruction before the cursor.");
        return new(job.Id,rows.ToArray(),retry);
    }
}
internal sealed class WebsiteSession
{
    private readonly object gate=new();
    private string owner, phase="offline", note="Open your linked NovelAI story in Edge.";
    private DateTime seen, deadline, lateUntil;
    private string late;
    private DateTime outdated;
    private DateTime writingSeen, linkSeen;
    internal bool AwaitingWebsite { get { lock(gate)return job!=null || (late!=null && DateTime.UtcNow<lateUntil); } }
    private readonly TimeSpan deliveryLimit;
    internal WebsiteSession(TimeSpan? deliveryLimit=null) =>
        this.deliveryLimit=deliveryLimit??TimeSpan.FromSeconds(115);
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
    internal async Task<(string Text,string Receipt)> Send(WebsiteRequest next,Action wake=null)
    {
        // An idle Edge tab may have missed a timer. Let it re-establish the
        // connection before assigning any work. Never replay an assigned job.
        if(wake!=null)
        {
            for(int i=0;i<30;i++)
            {
                lock(gate)if(Online || phase=="paused" || job!=null)break;
                if(i%10==0)wake();
                await Task.Delay(250);
            }
        }
        Task<(string,string)> pending;
        lock(gate)
        {
            if(job!=null || !Online || phase!="ready")throw Error("Website unavailable. Check the link in Advanced. No API request was made.");
            job=next with {ReplaceChanged=replaceChanged}; replaceChanged=false; cancelled=false;
            completion=new(TaskCreationOptions.RunContinuationsAsynchronously);
            pending=completion.Task;phase="queued";note="Waiting for the linked editor…";
            deadline=DateTime.UtcNow.AddSeconds(115);
        }
        wake?.Invoke();
        while(!pending.IsCompleted)
        {
            TimeSpan left;
            lock(gate)
            {
                if(job?.Id!=next.Id)break;
                left=deadline-DateTime.UtcNow;
                if(left<=TimeSpan.Zero)
                {
                    if(phase=="sent" && !cancelled)
                    {
                        late=job.Id;lateUntil=DateTime.UtcNow.AddMinutes(5);
                        Fail("Waiting for a late website result. It will arrive as a draft. Resume stops recovery without resending.");
                    }
                    else Fail("Website transfer stopped. Check the working copy before resuming. Nothing was resent.");
                    break;
                }
            }
            try {return await pending.WaitAsync(left>TimeSpan.FromSeconds(1)?TimeSpan.FromSeconds(1):left);}
            catch(TimeoutException) { }
        }
        return await pending;
    }
    internal object Handle(string action,WritingInput x,Action<WritingInput> recover=null)
    {
        lock(gate)
        {
            if(late!=null && DateTime.UtcNow>=lateUntil)
            {late=null;note="No late receipt. Inspect the linked copy before resuming.";}
            string OfflineNote()
            {
                if(DateTime.UtcNow<outdated)return "Reload Writing Link 1.1 at edge://extensions and reopen both tabs.";
                if(DateTime.UtcNow<linkSeen)return "Writing Link is running. Open the linked working copy from Advanced and check its Suite button.";
                if(DateTime.UtcNow<writingSeen)return "Writing is open. Check that Writing Link is enabled in this Edge profile.";
                return "Open NovelAI Writing and the linked copy in the same Edge profile. Both can stay in the background.";
            }
            object Status()=>new {online=Online,phase=Online?phase:"offline",active=job!=null,note=Online?note:OfflineNote()};
            if(action=="web-presence")
            {
                writingSeen=DateTime.UtcNow.AddSeconds(20);
                if(x.Note=="linked")linkSeen=writingSeen;
                return Status();
            }
            if(action=="web-status")return Status();
            if(action=="web-resume")
            {
                if(!Online || job!=null)throw Error("Check the website connection first.");
                late=null;replaceChanged=x.Name=="replace";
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
                if(x.Version!=110){outdated=DateTime.UtcNow.AddSeconds(15);throw Error("Reload Writing Link 1.1 in Edge.");}
                outdated=default;
                if(owner!=x.Token && job!=null && phase!="sent")
                    Fail("Writing reconnected before Send. Check the copy and resume.");
                if(owner!=x.Token)replaceChanged=false;
                owner=x.Token; seen=DateTime.UtcNow;
                if(job==null && phase!="paused"){phase="ready";note="Connected to NovelAI in Edge.";}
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
                return new {collect=job?.Id??late,cancel=cancelled?job?.Id:null};
            }
            if(action=="web-disconnect")
            {
                if(job!=null && phase!="sent")Fail("Disconnected before Send. Review the working copy.");
                else if(phase=="ready")phase="offline";
                owner=null;seen=default;
                return Status();
            }
            if(late!=null && late==x.Id)
            {
                if(action=="web-fail"){late=null;note="Website result unavailable. Check the copy before resuming.";return Status();}
                if(action!="web-result" || !ValidReply(x) || recover==null)throw Error("Invalid late website result.");
                recover(x);
                late=null;phase="ready";note="Recovered the verified response for review. Nothing was resent.";
                return Status();
            }
            if(job==null || job.Id!=x.Id)throw Error("Expired website request.");
            if(action=="web-backup")
            {
                if(phase!="claimed" || cancelled)throw Error("The transfer was cancelled or expired.");
                phase="backed-up";deadline=DateTime.UtcNow.AddMinutes(10);
                note="Preparing the backed-up working copy…";return new {ok=true};
            }
            if(action=="web-permit")
            {
                if(phase!="backed-up" || cancelled)throw Error("Missing backup, cancelled or previously sent.");
                phase="sent";deadline=DateTime.UtcNow+deliveryLimit;note="Waiting for NovelAI to finish…";return new {ok=true};
            }
            if(action=="web-fail")
            {
                Fail(string.IsNullOrWhiteSpace(x.Note)?"Website stopped. No automatic resend.":x.Note[..Math.Min(220,x.Note.Length)]);
                return Status();
            }
            if(action!="web-result")throw Error("Unknown website operation.");
            if(phase!="sent" || cancelled || !ValidReply(x))
            {Fail("No verified completion. Partial text withheld.");return Status();}
            note=x.Note;phase="ready";
            completion.SetResult((x.Text,note));completion=null;job=null;
            return Status();
        }
    }
    private static bool ValidReply(WritingInput x) => !string.IsNullOrWhiteSpace(x.Text) &&
        x.Text.Length<=30000 && x.Note is {Length:>0 and <=200} && x.Note.StartsWith("Website · native ",StringComparison.Ordinal);
}
