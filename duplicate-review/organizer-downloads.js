// Review archive evidence without changing the open post or the collection.
(() => {
  const open = button('Downloads…', show);
  $('collectionFolders').after(open);
  const dialog = el('dialog');
  dialog.className = 'downloads';
  dialog.setAttribute('aria-labelledby','downloadsTitle');
  const title = el('h2', 'Downloads');
  title.id = 'downloadsTitle';
  const collectionName = el('span', '', 'dl-collection');
  const roots = el('p', '', 'muted');
  const label = el('label', 'Gallery-dl archives (one path per line)');
  const paths = el('textarea');
  paths.id = 'downloadArchives';
  paths.rows = 3;
  paths.style.cssText = 'display:block;width:100%;margin:8px 0;background:var(--panel);color:inherit';
  label.htmlFor = paths.id;
  const controls = el('div', undefined, 'row');
  const postReview = archivePostReviewer(api, () => ({job,report}), showReport, () => {
    if (sourceReport && dialog.open) loadSourceReport();
  });
  const reviewPost = button('Review matches by post', () => postReview.open());
  const reviewVideos = button('Review videos without audio',downloadVideoReview(()=>job,()=>{
    refreshDownloads();
    if(sourceReport && dialog.open)loadSourceReport();
  }));
  reviewVideos.hidden = true;
  const olderVideos=button('Review older videos…',downloadVideoReview(()=>job,refreshDownloads,true));
  reviewPost.hidden = true;
  const browse = button('Browse…', async () => {
    try {
      const result = await api('pick-archive', {});
      if (result.path) {
        noArchive.checked = false;
        archiveEdited=true;
        paths.value = [...new Set([...archivePaths(), result.path])].join('\n');
        clear();
      }
    } catch (e) { status.textContent = e.message; }
  });
  const check = button('Preview archive', preview, 'primary');
  const close = button('Close', () => dialog.close());
  controls.append(browse, check, reviewPost);
  const status = el('p');
  status.setAttribute('role', 'status');
  const filter = el('select');
  filter.setAttribute('aria-label', 'Archive evidence');
  const names = {located:'Located by ID', quarantined:'In quarantine', check_file:'Check file',
    ambiguous:'Needs identity review', unlocated:'Review for recovery', unmapped:'Unmapped archive format'};
  const rows = el('div');
  const more = button('Show more', showMore);
  const explanation = el('p', '', 'muted');
  const source = el('input');
  source.type = 'url';
  source.id = 'downloadSource';
  source.style.cssText = 'width:100%;margin:5px 0 8px';
  const sourceLabel = el('label', 'Forum post or thread URL, or Instagram profile');
  sourceLabel.htmlFor = source.id;
  const run = button('Test one post', async () => {
    const requested = job;
    run.disabled = true;
    try {
      const state = await api('download-test', {job, url:source.value.trim(), archives:archivePaths(), no_archive:noArchive.checked});
      if (job === requested) present(state);
    } catch (e) { if (job === requested) { progress.textContent = e.message; run.disabled = !report && !noArchive.checked; } }
  });
  const noArchive = el('input');
  noArchive.type = 'checkbox';
  const noArchiveLabel = el('label');
  noArchiveLabel.append(noArchive, ' This collection has no download archive');
  function archivesReady() {
    if (noArchive.checked || (report && !report.issues.length)) return true;
    archivePanel.open = true;
    status.textContent = report?.issues.length ? 'Resolve the archive scan issues before downloading.' :
      archivePaths().length ? 'Click Preview archive to check the selected archive.' :
      'Choose your collection’s download archive, or select “This collection has no download archive”.';
    (archivePaths().length ? check : browse).focus();
    return false;
  }
  const download = button('Download thread', () => startThread(source.value.trim()), 'primary');
  function sourceControls() {
    const instagram = /^https:\/\/(www\.)?instagram\.com\//i.test(source.value.trim());
    download.textContent = instagram ? 'Download posts and reels' : 'Download thread';
    run.textContent = instagram ? 'Test post and reel' : 'Test one post';
  }
  source.addEventListener('input',sourceControls);
  const pause = button('Pause download', async () => {
    const requested = job;
    try {
      const state = await api('download-pause', {job});
      if (requested === job) present(state);
    } catch (e) { if (requested === job) progress.textContent = e.message; }
  });
  let startingJob, archiveEdited=false;
  async function startThread(url, resumeRun) {
    if (startingJob === job) return;
    if (resumeRun && Array.isArray(resumeRun.resume_archives) && !archiveEdited) {
      const saved = resumeRun.resume_archives;
      if (JSON.stringify(archivePaths()) !== JSON.stringify(saved)) clear();
      paths.value = saved.join('\n');
      noArchive.checked = saved.length===0;
    }
    if ((!resumeRun || !archivePaths().length) && !archivesReady()) {
      if (resumeRun) progress.textContent='This older download has no saved archive choice. Choose its archive below, then click Resume again.';
      return;
    }
    const requested = startingJob = job;
    download.disabled = true;
    try {
      const archives = archivePaths();
      const no_archive = noArchive.checked;
      const stillCurrent = () => job===requested && data?.job===requested && dialog.open &&
        noArchive.checked===no_archive && JSON.stringify(archivePaths())===JSON.stringify(archives);
      async function recheck() {
        progress.textContent='Checking the saved archive before resuming…';
        await preview(true);
        if (!stillCurrent()) return false;
        if (!report || report.issues.length) {
          archivePanel.open=true;
          progress.textContent=status.textContent;
          return false;
        }
        return true;
      }
      const needsCheck = resumeRun && !no_archive && (!report || report.issues.length);
      if (needsCheck && !await recheck()) return;
      const start = () => api('download-thread',{job:requested,url,archives,no_archive});
      progress.textContent=resumeRun?'Resuming download…':'Starting download…';
      let state;
      try { state=await start(); }
      catch (e) {
        // The service may have restarted while this tab kept its preview.
        if (!resumeRun || no_archive || needsCheck || !stillCurrent() ||
            !e.message.includes('Preview this collection')) throw e;
        if (!await recheck()) return;
        state=await start();
      }
      if (requested === job) {
        progress.textContent='';
        archiveEdited=false;
        pilot.open=archivePanel.open=false;
        present(state);
      }
    } catch (e) {
      if (requested===job) progress.textContent=e.message;
    } finally {
      if (startingJob===requested) startingJob=undefined;
      if (requested===job) download.disabled=workerRunning;
    }
  }
  const progress = el('p', '', 'muted');
  progress.setAttribute('role', 'status');
  const recent = el('div');
  const pilot = el('details');
  const previewSource = button('Preview source changes', () => {
    if (!archivesReady()) return;
    previewCategory.value='new';
    previewOffset=0;
    loadSourceReport('start');
  });
  const previewPanel=el('section');
  const previewHeading=el('strong');
  const previewSummary=el('p');
  previewSummary.setAttribute('role','status');
  const previewCategory=el('select');
  previewCategory.setAttribute('aria-label','Source preview results');
  const groups={new:'New to your archives and intake',known:'Already accounted for',review:'Needs review',issues:'Listing issues'};
  for (const [key,label] of Object.entries(groups)) previewCategory.add(new Option(label,key));
  const recoveryOption=new Option('Available for recovery','recovery');
  previewCategory.add(recoveryOption);
  const recoverySelection=new Set();
  let recovering=false,workerRunning=false;
  async function decideRecovery(excludeFiles) {
    if(recovering || !recoverySelection.size || !report?.snapshot)return;
    const requested=job;
    recovering=true;
    recover.disabled=exclude.disabled=true;
    try {
      const state=await api(excludeFiles?'recovery-exclude':'download-recover',{job,snapshot:report.snapshot,token:sourceReport.token,keys:[...recoverySelection]});
      if(job===requested){recoverySelection.clear();present(state);loadSourceReport();}
    } catch(e){if(job===requested)progress.textContent=e.message;}
    finally {recovering=false;recover.disabled=exclude.disabled=!recoverySelection.size || workerRunning;}
  }
  const recover=button('Recover selected files',()=>decideRecovery(false),'primary');
  const exclude=button('Don’t recover selected',()=>decideRecovery(true));
  recover.hidden=exclude.hidden=true;
  const excludedPanel=el('dialog');
  excludedPanel.setAttribute('aria-label','Excluded from recovery');
  excludedPanel.style.cssText='width:min(720px,93vw);max-height:80vh;overflow:auto';
  const excludedRows=el('div'),excludedStatus=el('p');
  let excludedOffset=0;
  const excludedPrev=button('Previous files',()=>showExcluded(excludedOffset-40));
  const excludedNext=button('Next files',()=>showExcluded(excludedOffset+40));
  excludedPanel.append(el('h2','Excluded from recovery'),excludedStatus,excludedPrev,excludedNext,
    button('Close',()=>excludedPanel.close()),excludedRows);
  document.body.append(excludedPanel);
  const excludedList=button('Excluded from recovery',()=>{
    excludedPanel.showModal();
    showExcluded(0);
  });
  excludedList.hidden=true;
  controls.append(excludedList);
  async function showExcluded(offset,key) {
    excludedPanel.inert=true;
    try {
      const result=await api(key?'recovery-restore':'recovery-exclusions',{job,key,offset});
      excludedOffset=result.offset;
      excludedRows.replaceChildren();
      excludedPrev.disabled=!excludedOffset;
      excludedNext.disabled=excludedOffset+result.items.length>=result.total;
      excludedStatus.textContent=result.total+' excluded. Restoring a file makes it eligible for review again.';
      for(const item of result.items){
        const row=el('section',undefined,'match');
        row.append(el('strong',item.name),el('span',item.key+' · '+item.post),
          button('Restore to review',()=>showExcluded(excludedOffset,item.key)));
        excludedRows.append(row);
      }
      if(key){refreshDownloads();if(sourceReport)loadSourceReport();}
    } catch(e){excludedStatus.textContent=e.message;}
    finally {excludedPanel.inert=false;}
  }
  const previous=button('Previous results',()=>{previewOffset=Math.max(0,previewOffset-40);loadSourceReport();});
  const next=button('Next results',()=>{previewOffset+=40;loadSourceReport();});
  const stopPreview=button('Stop preview',()=>loadSourceReport('stop'));
  const reviewSource=button('Review matching posts',()=>postReview.open(undefined,true),'primary');
  reviewSource.hidden=true;
  const previewRows=el('div');
  const previewControls=el('div',undefined,'row');
  previewControls.append(reviewSource,previewCategory,recover,exclude,previous,next,stopPreview);
  previewPanel.append(previewHeading,previewSummary,previewControls,previewRows);
  previewPanel.hidden=true;
  let previewTimer, previewSeq=0, previewOffset=0, sourceReport;
  previewCategory.onchange=()=>{previewOffset=0;loadSourceReport();};
  async function loadSourceReport(action='report') {
    clearTimeout(previewTimer);
    const seq=++previewSeq, requested=job;
    if (action==='start') previewSource.disabled=true;
    try {
      const snapshot=postReview.isOpen() ? null : report?.snapshot;
      const {report:r,archive}=await api('source-preview-'+action,{job,url:source.value.trim(),archives:archivePaths(),snapshot,
        no_archive:noArchive.checked,category:previewCategory.value,offset:previewOffset,token:sourceReport?.token});
      if (seq!==previewSeq || job!==requested || !dialog.open) return;
      sourceReport=r;
      if (archive && snapshot===report?.snapshot) showReport(archive);
      reviewSource.hidden=!(r && report?.source_token===r.token && report?.source_posts?.length);
      previewPanel.hidden=!r;
      previewSource.disabled=r?.phase==='running';
      if (!r) return;
      recoverySelection.clear();
      recover.hidden=exclude.hidden=r.category!=='recovery';
      recover.disabled=exclude.disabled=true;
      recoveryOption.textContent='Available for recovery ('+r.recovery_count+')';
      previewHeading.textContent='Source preview · '+r.source;
      const phase={running:'Checking source…',finished:'Preview complete',partial:'Incomplete preview',
        stopped:'Preview stopped',interrupted:'Preview interrupted'}[r.phase];
      previewSummary.textContent=[phase,r.posts+' posts',...Object.entries(groups).map(([k,v])=>(r.counts[k]||0)+' '+v.toLowerCase()),r.note].filter(Boolean).join(' · ');
      for (const option of previewCategory.options) if(option!==recoveryOption) option.textContent=groups[option.value]+' ('+(r.counts[option.value]||0)+')';
      previous.disabled=!previewOffset;
      next.disabled=previewOffset+r.rows.length>=(r.category==='recovery'?r.recovery_count:r.counts[r.category]||0);
      stopPreview.hidden=r.phase!=='running';
      stopPreview.disabled=action==='stop' || r.stopping;
      previewRows.replaceChildren();
      const missing=(r.category==='recovery' && report?.snapshot) ?
        new Set(report.rows.filter(row=>row.status==='unlocated' && !row.candidates?.length).map(row=>row.key)) : null;
      if(r.category==='recovery' && !report?.snapshot)previewRows.append(el('p','Preview this collection’s archives to choose files for recovery.'));
      for (const row of r.rows) {
        const entry=el('div',undefined,'match');
        entry.style.cssText='display:block;overflow-wrap:anywhere';
        if(missing?.has(row.id) && r.phase!=='running'){
          const check=el('input');
          check.type='checkbox';
          check.setAttribute('aria-label','Recover '+(row.name || row.id));
          check.onchange=()=>{
            if(check.checked)recoverySelection.add(row.id);else recoverySelection.delete(row.id);
            recover.disabled=exclude.disabled=recovering || workerRunning || !recoverySelection.size;
          };
          entry.append(check);
        }
        const post=el('a',row.post);
        post.href=row.post;post.target='_blank';post.rel='noopener noreferrer';
        entry.append(el('strong',row.name || row.source || row.id),el('div',[row.reason,row.id,row.day,row.position && 'Position '+row.position,
          row.appearances>1 && row.appearances+' appearances'].filter(Boolean).join(' · ')),post);
        previewRows.append(entry);
      }
      if (r.phase==='running') previewTimer=setTimeout(()=>loadSourceReport(),3000);
    } catch(e) {
      if (seq===previewSeq && job===requested) {
        progress.textContent=e.message;
        previewSource.disabled=false;
      }
    }
  }
  const compare = button('Review downloaded copies…', async () => {
    compare.disabled = true;
    try {
      await api('download-compare', {job,scope:data.scope});
      location.assign('/');
    } catch (e) { status.textContent = e.message; }
    finally { compare.disabled = false; }
  });
  const setupActions = el('div', undefined, 'dl-actions');
  setupActions.append(download, previewSource, run);
  pilot.append(el('summary', 'Download from a source'), sourceLabel, source, setupActions, previewPanel);
  const hero = el('section', undefined, 'dl-hero');
  const phase = el('span', '', 'dl-phase');
  const heading = el('h3');
  const subtitle = el('p', '', 'muted');
  const command = el('div', undefined, 'dl-command');
  const heroHead = el('div', undefined, 'dl-hero-head');
  const identity = el('div');
  identity.append(phase,heading,subtitle);
  command.append(pause);
  heroHead.append(identity,command);
  const metrics = el('div', undefined, 'dl-metrics');
  const meter = el('progress');
  const meterLabel = el('p', '', 'dl-caption');
  const liveNote = el('p', '', 'dl-note');
  const currentPost = el('strong', '', 'dl-current-post');
  const intakeSummary = el('p', '', 'dl-caption');
  const lastIssue = el('p', '', 'dl-note');
  hero.append(heroHead,metrics,meter,meterLabel,currentPost,intakeSummary,liveNote,lastIssue);
  const archivePanel = el('details', undefined, 'dl-fold');
  archivePanel.append(el('summary','Download archive'),roots,label,paths,controls,noArchiveLabel,status,filter,explanation,rows,more);
  const activity = el('details', undefined, 'dl-fold');
  activity.append(el('summary','Recent activity and errors'),recent);
  const failurePanel = el('details',undefined,'dl-fold');
  const failureGroup = el('select');
  failureGroup.setAttribute('aria-label','Failure reason');
  const failureLabels = {attention:'Needs investigation',unavailable:'Reported unavailable',unsupported:'Unsupported links',all:'All recorded issues'};
  for (const [value,label] of Object.entries(failureLabels)) failureGroup.add(new Option(label,value));
  const failureRefresh = button('Refresh report',()=>loadFailures(true));
  const failureList = el('div');
  const failureStatus = el('p','','muted');
  failureStatus.setAttribute('role','status');
  const failureBack = button('Previous issues',()=>{failureOffset=Math.max(0,failureOffset-40);loadFailures();});
  const failureNext = button('Next issues',()=>{failureOffset+=40;loadFailures();});
  const failureActions = el('div',undefined,'dl-actions');
  failureActions.append(failureGroup,failureRefresh);
  const failurePages = el('div',undefined,'dl-actions');
  failurePages.append(failureBack,failureNext);
  failurePanel.append(el('summary','Download failure report'),failureActions,failureStatus,failureList,failurePages);
  let failureOffset=0,failureSnapshot=null,failureRequest=0;
  async function loadFailures(reset=false) {
    if (reset) {failureOffset=0;failureSnapshot=null;}
    const seq=++failureRequest,requestedJob=job;
    failureBack.disabled=failureNext.disabled=true;
    failureList.replaceChildren();
    failureStatus.textContent='Reading recorded attempts…';
    try {
      const response=await api('download-failures',{job,group:failureGroup.value,offset:failureOffset,snapshot:failureSnapshot});
      if (seq!==failureRequest || requestedJob!==job || !dialog.open || !failurePanel.open) return;
      failureSnapshot=response.snapshot;
      const total=Object.values(response.counts).reduce((sum,n)=>sum+n,0);
      for (const option of failureGroup.options) {
        const count=option.value==='all'?total:response.counts[option.value] || 0;
        option.textContent=failureLabels[option.value]+' ('+count.toLocaleString()+')';
      }
      failureStatus.textContent=response.matching ?
        (failureOffset+1)+'–'+(failureOffset+response.rows.length)+' of '+response.matching.toLocaleString()+' recorded issues · Includes earlier attempts and retries.' :
        'No recorded issues in this group.';
      for (const row of response.rows) {
        const entry=el('div',undefined,'dl-issue');
        const number=/\/posts\/(\d+)/.exec(row.post)?.[1];
        const post=number ? 'Post '+number : row.post;
        const position=row.position ? 'Position '+[row.position,...row.child].join('.') : '';
        entry.append(el('strong',row.reason),el('div',row.item),el('small',[post,position,row.key!==row.item && row.key,row.host,row.stage,row.when && row.when+' UTC'].filter(Boolean).join(' · '),'muted'));
        failureList.append(entry);
      }
      failureBack.disabled=failureOffset===0;
      failureNext.disabled=failureOffset+response.rows.length>=response.matching;
    } catch(e) { if(seq===failureRequest && requestedJob===job) failureStatus.textContent=e.message; }
  }
  failureGroup.onchange=()=>{failureOffset=0;loadFailures();};
  failurePanel.ontoggle=()=>{if(failurePanel.open && dialog.open) loadFailures(true);};
  const otherRuns = el('div', undefined, 'dl-runs');
  const storage = el('p', '', 'muted');
  const phases = {running:'Downloading',paused:'Paused',interrupted:'Interrupted',pausing:'Pausing',
    finished:'Finished',source_error:'Source needs attention'};
  function sourceName(thread) {
    if (!thread) return '';
    try {
      const parts = new URL(thread.url).pathname.split('/').filter(Boolean);
      return thread.instagram ? '@'+parts[0] : (parts[1] || '').replace(/\.\d+$/,'').replace(/-/g,' ');
    } catch { return thread.url; }
  }
  function metric(label,value,style) {
    const box = el('div',undefined,'dl-metric '+style);
    box.append(el('b',value.toLocaleString()),el('span',label));
    return box;
  }
  function resume(thread) {
    return button(thread.phase==='finished' ? 'Retry failed items' : (thread.instagram?'Resume profile':'Resume thread'),()=>startThread(thread.url,thread));
  }
  let dashboardKey, activityKey;
  function dashboard(state) {
    const threads = state.threads || [];
    const thread = threads.find(t=>t.phase==='running' || t.phase==='pausing') || threads[0];
    const key = JSON.stringify([threads,state.running,state.can_pause]);
    if (dashboardKey === key) return;
    dashboardKey = key;
    const currentPhase = (thread && (!state.running || ['running','pausing'].includes(thread.phase))) ? thread.phase :
      (state.running ? 'running' : 'idle');
    const current = currentPhase==='running' && thread?.phase!=='running' ? null : thread;
    hero.dataset.phase = currentPhase;
    phase.textContent = phases[currentPhase] || 'Idle';
    heading.textContent = current ? sourceName(current) : (state.running?'Starting download':'No active download');
    subtitle.textContent = current ? (current.instagram?'Instagram · Posts and reels':'Forum thread · Page '+current.page+' indexed') : '';
    metrics.replaceChildren();
    meter.hidden = meterLabel.hidden = metrics.hidden = !current;
    if (current && !current.instagram && current.images) {
      const images = current.images;
      const discovering = current.next_page != null || current.checked+current.failed < current.posts;
      const remaining = !images.remaining && discovering ? '0 known' : images.remaining;
      metrics.append(metric('Images remaining',remaining,''),
        metric('Saved or located',images.saved,'ok'),metric('Need attention',images.attention,'warn'),
        metric('Skipped',images.skipped,''));
      meter.max = Math.max(1,images.found);
      meter.value = images.found-images.remaining;
      const postsDone = current.checked + current.failed;
      meterLabel.textContent = images.found.toLocaleString()+' identified images · '+
        postsDone.toLocaleString()+' of '+current.posts.toLocaleString()+' discovered posts processed';
      if (current.local_matches) meterLabel.textContent += ' · '+current.local_matches.toLocaleString()+' links matched locally';
      if (current.album_local_matches) meterLabel.textContent += ' · '+current.album_local_matches.toLocaleString()+' album files matched locally';
      if (images.pending_sources) meterLabel.textContent += ' · '+images.pending_sources.toLocaleString()+' source links to check';
      if (current.next_page != null || postsDone<current.posts) meterLabel.textContent += ' · More images may be found';
      meter.setAttribute('aria-label','Progress through identified images');
    } else if (current) {
      const unit = current.instagram?'items':'posts';
      const done = current.checked + current.failed;
      metrics.append(metric(current.instagram?'Items found':'Posts found',current.posts,''),
        metric('Checked',current.checked,'ok'),metric('Failed',current.failed,'warn'),
        metric(current.instagram?'Items remaining':'Posts queued',Math.max(0,current.posts-done),''));
      meter.max = Math.max(1,current.posts);
      meter.value = done;
      meterLabel.textContent = done.toLocaleString()+' of '+current.posts.toLocaleString()+' discovered '+unit+' processed';
      if (!current.instagram && current.next_page != null) meterLabel.textContent += ' · More pages to check';
      meter.setAttribute('aria-label',meterLabel.textContent);
    }
    const post = currentPhase==='running' && current?.current_post;
    currentPost.hidden = !post;
    if (post) {
      const link = post.position ? ' · Checking link #'+post.position : '';
      const left = post.links_left == null ? '' : ' · '+post.links_left+
        (post.links_left===1?' link left in this post':' links left in this post');
      currentPost.textContent = 'Post #'+post.id+link+left+' · '+post.records.toLocaleString()+
        (post.records===1?' media item recorded':' media items recorded');
    }
    for (const child of [...command.children]) if (child!==pause) child.remove();
    if (current && !state.running && (current.phase!=='finished' || current.failed)) command.append(resume(current));
    otherRuns.replaceChildren();
    for (const other of threads.filter(t=>t!==current)) {
      const line=el('div',undefined,'dl-run');
      line.append(el('strong',sourceName(other)),el('span',phases[other.phase] || other.phase,'muted'));
      if (!state.running && (other.phase!=='finished' || other.failed)) line.append(resume(other));
      otherRuns.append(line);
    }
  }
  pause.hidden = true;
  let timer;
  function present(state) {
    clearTimeout(timer);
    hero.hidden=false;
    if (dashboardKey===undefined) {
      pilot.open=!state.running && !state.threads?.length;
      if (state.running) archivePanel.open=false;
    }
    const completed=workerRunning && !state.running;
    workerRunning=state.running;
    recover.disabled=exclude.disabled=recovering || workerRunning || !recoverySelection.size;
    excludedList.hidden=!state.excluded_count;
    excludedList.textContent='Excluded from recovery ('+(state.excluded_count || 0)+')';
    if(completed && sourceReport && dialog.open)loadSourceReport();
    reviewVideos.hidden = !state.held_videos;
    reviewVideos.textContent = 'Review videos without audio ('+(state.held_videos || 0)+')';
    dashboard(state);
    intakeSummary.textContent = state.intake_counts ? 'Collection intake · '+(state.intake_counts.complete || 0).toLocaleString()+' files saved' : '';
    const issue = state.attempts.flatMap(a=>a.outcomes).find(item=>item.status==='failed');
    lastIssue.textContent = issue ? 'Recent issue · '+(issue.reason || issue.error || 'See download failure report.') : '';
    liveNote.textContent = state.running && state.imagepond_wait > 0 ?
      'ImagePond rate limit · Next request available in '+state.imagepond_wait+'s' :
      (state.message || '');
    run.disabled = state.running || (!noArchive.checked && (!report || !!report.issues.length));
    download.disabled = state.running;
    pause.hidden = !state.can_pause;
    storage.textContent = state.intake_folder ? 'Intake folder · '+state.intake_folder : '';
    if (dialog.open) timer = setTimeout(refreshDownloads, state.running ? 3000 : 10000);
    const key = JSON.stringify(state.attempts);
    if (activityKey===key) return;
    activityKey = key;
    const expanded = new Set([...recent.querySelectorAll('details[open]')].map(d=>d.dataset.key));
    recent.replaceChildren();
    const states = {complete:'Saved to intake', reused:'Already verified', failed:'Failed',
      quarantined:'In quarantine', located:'Located by archive ID', recovery:'Review for recovery',
      archive_review:'Archive entry needs review', unsupported:'Unsupported source', review_streams:'Review video without audio',
      protected:'Skipped because a prior file or decision was found',excluded:'Excluded from recovery',
      check_file:'Inspect archived file',limited:'More items remain beyond the pilot limit'};
    for (const attempt of state.attempts) {
      const entry = el('details',undefined,'dl-attempt');
      entry.dataset.key = attempt.post+' '+attempt.when;
      entry.open = expanded.has(entry.dataset.key);
      const summary = el('summary');
      const id = /\/posts\/(\d+)/.exec(attempt.post)?.[1];
      summary.append(el('strong', id ? 'Post '+id : attempt.post),
        el('span',Object.entries(attempt.counts || {}).map(([s,n])=>n+' '+(states[s] || s).toLowerCase()).join(' · '),'muted'));
      entry.append(summary);
      for (const item of attempt.outcomes) entry.append(el('p',
        [item.position && 'Position ' + [item.position, ...(item.child || [])].join('.'), item.key || item.source,
          states[item.status] || item.status, item.local_match || item.redirect_match, item.reason || item.error].filter(Boolean).join(' · ')));
      if (attempt.count > attempt.outcomes.length) entry.append(el('p', 'Showing the first '+attempt.outcomes.length+' of '+attempt.count+' outcomes.'));
      recent.append(entry);
    }
    if (!recent.childElementCount) recent.append(el('p','No recent activity.','muted'));
  }
  async function refreshDownloads() {
    const requested = job;
    try {
      const state = await api('download-status', {job});
      if (job === requested && dialog.open) present(state);
    } catch (e) {
      if (requested===job && dialog.open) {
        liveNote.textContent='Status unavailable · Showing the last update. Retrying…';
        clearTimeout(timer);
        timer=setTimeout(refreshDownloads,5000);
      }
    }
  }
  dialog.addEventListener('close', () => {
    clearTimeout(timer);
    clearTimeout(previewTimer);
    previewSeq++;
    if (job === data?.job) refresh().catch(e => toast(e.message));
  });
  const header = el('header',undefined,'dl-header');
  header.append(title,collectionName,close);
  const body = el('div',undefined,'dl-body');
  pilot.className='dl-fold';
  const review = el('div');
  review.append(el('p','Finished photos appear in Posts. Start a comparison batch to review possible copies side by side. It replaces the current duplicate scan. Downloads can continue.'),compare);
  review.className='dl-review';
  review.append(reviewVideos,olderVideos);
  body.append(hero,progress,otherRuns,failurePanel,pilot,archivePanel,activity,review);
  activity.append(storage);
  dialog.append(header,body);
  document.body.append(dialog);
  let job, report, filtered = [], visible = 0;
  function archivePaths() { return paths.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean); }
  function clear() {
    report = null;
    recoverySelection.clear();
    recover.hidden=exclude.hidden=true;
    reviewSource.hidden = true;
    reviewPost.hidden = true;
    run.disabled = true;
    rows.replaceChildren();
    filter.hidden = more.hidden = true;
    explanation.textContent = '';
  }
  function show() {
    if (!data?.job) return toast('Choose a collection first.');
    progress.textContent='';
    failurePanel.open=false;
    failureGroup.value='attention';
    failureRequest++;
    dashboardKey=undefined;
    if (job !== data.job) {
      job = data.job;
      archiveEdited=false;
      clear();
      paths.value = localStorage.getItem('download-archives-'+job) || '';
      noArchive.checked = false;
      previewPanel.hidden=true;
      sourceReport=null;previewOffset=0;previewCategory.value='new';
      source.value = '';
      sourceControls();
      recent.replaceChildren();
      dashboardKey=activityKey=undefined;
      progress.textContent='';
      hero.hidden = true;
      otherRuns.replaceChildren();
      pilot.open = archivePanel.open = activity.open = false;
      status.textContent = '';
    }
    roots.textContent = 'Compare archives with files in ' + data.roots.join(', ');
    collectionName.textContent = $('collectionPicker').selectedOptions[0]?.textContent || '';
    dialog.showModal();
    refreshDownloads();
    loadSourceReport();
  }
  async function preview(resuming=false) {
    const archives = archivePaths();
    if (!archives.length) { paths.focus(); return; }
    const requested = job;
    clear();
    check.disabled = true;
    status.textContent = 'Checking archive IDs and collection folders…';
    try {
      const result = await api('download-preview', {job, archives});
      if (requested !== job || requested !== data?.job || noArchive.checked ||
          JSON.stringify(archives)!==JSON.stringify(archivePaths())) return;
      localStorage.setItem('download-archives-'+job, paths.value);
      if (resuming!==true) refreshDownloads();
      showReport(result);
      if (result.source_token) loadSourceReport();
    } catch (e) { if (requested === job) status.textContent = e.message; }
    finally { check.disabled = false; }
  }
  function showReport(result) {
      report = result;
      reviewSource.hidden=!(sourceReport && result.source_token===sourceReport.token && result.source_posts?.length);
      reviewPost.hidden = !result.groups?.length;
      status.textContent = result.archive_entries.toLocaleString() + ' distinct archive entries · ' +
        result.files.toLocaleString() + ' local media paths checked.' +
        (result.partial_streams ? ' ' + result.partial_streams + ' unfinished streams.' : '') +
        (result.issues.length ? ' Incomplete scan. ' + result.issues.join(' · ') : '');
      filter.replaceChildren();
      for (const [key, name] of Object.entries(names)) {
        filter.add(new Option(name + ' (' + result.counts[key].toLocaleString() + ')', key));
      }
      filter.hidden = false;
      filter.value = result.counts.unlocated ? 'unlocated' : 'located';
      choose();
  }
  function choose() {
    filtered = report.rows.filter(row => row.status === filter.value);
    visible = 0;
    rows.replaceChildren();
    explanation.textContent = {
      located:'These archive IDs match local files. The evidence appears beside each path.',
      quarantined:'These IDs have a local quarantine record. Their previous duplicate decisions stay in effect.',
      check_file:'A matching file exists but needs inspection.',
      ambiguous:'These names need more evidence. Candidate paths stay in review.',
      unlocated:'These IDs have a known filename format, but no matching file was located. Files may have moved or been renamed.',
      unmapped:'Preview the original post or thread to compare its source IDs and filenames with this archive.'
    }[filter.value];
    showMore();
  }
  function showMore() {
    for (const row of filtered.slice(visible, visible + 40)) {
      const item = el('div', undefined, 'match');
      item.style.cssText = 'display:block;overflow-wrap:anywhere';
      item.append(el('strong', row.key));
      for (const copy of row.copies) item.append(el('p', (copy.evidence || 'Archive ID in filename')+' · '+copy.path, 'muted'));
      for (const copy of row.candidates || []) item.append(el('p', 'Possible file · '+copy.path, 'muted'));
      for (const id of new Set((row.candidates || []).map(copy=>copy.post))) {
        if (report.groups?.some(group=>group.post===id)) item.append(button('Review post '+id,()=>postReview.open(id)));
      }
      rows.append(item);
    }
    visible += 40;
    more.hidden = visible >= filtered.length;
  }
  filter.onchange = choose;
  paths.oninput = () => { archiveEdited=true; noArchive.checked = false; clear(); };
  noArchive.onchange = () => { archiveEdited=true; if (noArchive.checked) { paths.value=''; clear(); } refreshDownloads(); };
  clear();
})();
