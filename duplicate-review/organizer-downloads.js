// Review archive evidence without changing the open post or the collection.
(() => {
  const open = button('Downloads…', show);
  open.id='openDownloads';
  open.disabled=true;
  let badgeJob;
  new MutationObserver(()=>{
    open.disabled=!data?.job;
    if(data?.job && data.job!==badgeJob){
      badgeJob=data.job;
      open.textContent='Downloads…';
      watchBadge();
    }
  }).observe($('collectionPicker'),{childList:true});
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
  const retryNote=el('p','','muted');
  retryNote.setAttribute('role','status');
  retryNote.hidden=true;
  let retryStarted=0;
  const reviewVideos = button('Review held videos',downloadVideoReview(()=>job,state=>{
    if(state && dialog.open) {
      retryStarted=Date.now();
      present(state);
      retryNote.scrollIntoView({block:'nearest'});
    } else {
      if(!retryStarted)retryNote.hidden=true;
      refreshDownloads();
    }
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
    // The manual thread worker does not inherit Auto-download's media choice or duplicate queue.
    const saved=new Set((state.auto?.sources||[]).map(s=>s.url));
    const managed=new Set((state.auto?.batch?.rows||[]).filter(s=>s.kind==='SocialMediaGirls').map(s=>s.url));
    const key = JSON.stringify([threads,state.running,state.can_pause,[...saved],[...managed]]);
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
    function recovery(host,row){
      if(!row||state.running||(row.phase==='finished'&&!row.failed))return;
      if(row.instagram||(!saved.has(row.url)&&!managed.has(row.url)&&!('auto_mode' in row))){
        host.append(resume(row));return;
      }
      if(saved.has(row.url)){
        host.append(el('span','Use Auto-download above for this thread.','dl-caption'));return;
      }
      host.append(button('Restore source…',()=>{
        autoSources.open=true;
        if(autoUrl.value.trim()||autoPaths.value.trim()){
          autoAlert.textContent='Save or clear the current source fields first.';
        }else{
          autoUrl.value=row.url;
          autoPaths.value=(row.resume_archives||[]).join('\n');
          autoMedia.value=row.auto_mode==='both'?'both':'photos';
          autoAlert.textContent='Review the source and choose Save source. This does not start a download.';
        }
        autoUrl.focus();
      }));
    }
    recovery(command,current);
    otherRuns.replaceChildren();
    for (const other of threads.filter(t=>t!==current)) {
      const line=el('div',undefined,'dl-run');
      line.append(el('strong',sourceName(other)),el('span',phases[other.phase] || other.phase,'muted'));
      recovery(line,other);
      otherRuns.append(line);
    }
  }
  pause.hidden = true;
  let timer;
  const autoBox=el('section',undefined,'ad-box');
  const autoHeading=el('div',undefined,'dl-hero-head');
  const autoPhase=el('span','Auto-download','dl-phase');
  const autoSelect=el('div',undefined,'ad-picks'),autoMedia=el('select');
  autoSelect.setAttribute('role','group');
  autoSelect.setAttribute('aria-label','Saved sources');
  const allSources=el('input'),allLabel=el('label'),allText=el('span');
  allSources.type='checkbox';allSources.setAttribute('aria-label','All sources');
  allLabel.append(allSources,allText);
  const sourceChecks=()=>[...autoSelect.querySelectorAll('input[data-url]')];
  const selectedUrls=()=>sourceChecks().filter(c=>c.checked).map(c=>c.dataset.url);
  function setChecks(save=false){
    const boxes=sourceChecks(),chosen=selectedUrls();
    allSources.indeterminate=chosen.length>0&&chosen.length<boxes.length;
    allSources.checked=!!boxes.length&&chosen.length===boxes.length;
    allText.textContent='All sources · '+chosen.length+'/'+boxes.length;
    autoRun.disabled=allSources.disabled||!chosen.length;
    if(save)try{localStorage.setItem('auto-source-picks-'+job,JSON.stringify(chosen))}catch{}
  }
  allSources.onchange=()=>{
    for(const c of sourceChecks())c.checked=allSources.checked;
    setChecks(true);
  };
  autoMedia.setAttribute('aria-label','Media to download');
  autoMedia.append(new Option('Photos only','photos'),new Option('Photos and videos','both'));
  const autoAlert=el('p','','dl-note');
  autoAlert.setAttribute('role','status');
  const scanMode=el('select');
  scanMode.setAttribute('aria-label','How far to check');
  scanMode.append(new Option('New posts · automatic','auto'),new Option('Full rescan','full'));
  scanMode.title='Automatic checks all posts the first time, then overlaps the previous check. Full rescan checks older posts too. Known files stay skipped.';
  let resumeToken='';
  const autoRun=button('Download new',()=>{
    if(resumeToken&&!confirm('Start a new check instead? This replaces the paused position. Saved files and review decisions stay in Workbench.'))return;
    if(autoUrl.value.trim()){
      autoSources.open=true;
      autoAlert.textContent='This link is still unsaved. Save the source or clear the link before starting the download.';
      autoUrl.focus();
      return;
    }
    autoAction('auto-start',{urls:selectedUrls(),mode:autoMedia.value,full_scan:scanMode.value==='full',replace:resumeToken});
  },'primary');
  const autoResume=button('Resume',()=>autoAction('auto-start',{resume:resumeToken}),'primary');
  const autoPause=button('Pause',()=>autoAction('download-pause',{}));
  autoResume.hidden=autoPause.hidden=true;
  const autoReview=button('Open in Groups',()=>dialog.close('groups'));
  const autoMatch=button('Auto-match cleared photos',()=>dialog.close('matches'),'primary');
  autoMatch.title='Find draft Sets across the collection. Review the results before importing.';
  const skipped=button('View skipped',openInbox);
  const pairReview=button('Review duplicates',openDuplicateReview,'primary');
  const runChecks=()=>autoAction('auto-start',{check_only:true,recheck_saved:screenAgain.dataset.saved==='yes',mode:autoMedia.value});
  const screenAgain=button('Check duplicates',runChecks);
  const reviewActions=el('div',undefined,'dl-actions');
  reviewActions.append(screenAgain,pairReview,autoMatch,autoReview,skipped);
  const autoControls=el('div',undefined,'dl-actions');
  const autoSummary=el('div'),autoSources=el('details'),savedList=el('div'),autoEdit=el('div',undefined,'dl-actions');
  const autoUrl=el('input'),autoPaths=el('textarea');
  autoUrl.placeholder='Paste a profile or thread link';
  autoUrl.setAttribute('aria-label','Auto-download link');
  autoUrl.type='url';autoUrl.style.flex='1 1 290px';
  autoPaths.placeholder='Optional gallery-dl archives, one path per line';
  autoPaths.setAttribute('aria-label','History for this source');
  autoPaths.rows=2;autoPaths.style.width='100%';
  const autoAdd=button('Save source',()=>autoAction('auto-save',{url:autoUrl.value.trim(),archives:autoPaths.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)}));
  const pickOld=button('Link old archive…',async()=>{
    try{const r=await api('pick-archive',{});if(r.path)autoPaths.value=[autoPaths.value,r.path].filter(Boolean).join('\n')}
    catch(e){autoAlert.textContent=e.message}
  });
  autoEdit.append(autoUrl,pickOld,autoAdd);
  autoSources.append(el('summary','Manage sources'),savedList,el('p','Instagram, X, Picazor or TWPornstars profiles · FamousBoard (ImageTwist) or SocialMediaGirls threads','dl-caption'),autoEdit,autoPaths);
  autoHeading.append(autoPhase,reviewActions);
  autoControls.append(autoMedia,scanMode,autoRun,autoResume,autoPause);
  autoBox.append(autoHeading,autoSelect,autoControls,autoSummary,autoAlert,autoSources);
  let autoKey,autoBusy=false,badgeTimer,autoSeq=0;
  async function autoAction(action,fields){
    if(autoBusy)return;
    const requested=job;
    autoBusy=true;autoRun.disabled=autoAdd.disabled=autoResume.disabled=autoPause.disabled=true;
    autoAlert.textContent=action==='auto-start'?'Starting…':'';
    try{
      const result=await api(action,{job,...fields});
      if(requested!==job)return;
      if(action==='auto-start')scanMode.value='auto';
      if(action==='auto-save'){autoUrl.value=autoPaths.value='';autoAlert.textContent=fields.remove?'Removed source. History kept.':'Source saved.';}
      else autoAlert.textContent=action==='download-pause'?'Pausing after the current transfer…':'';
      present(result);
    }catch(e){if(requested===job){autoAlert.textContent=e.message;refreshDownloads()}}
    finally{autoBusy=false}
  }
  function sourceIssues(batch){
    return (batch?.rows||[]).filter(row=>['Stopped','Needs attention'].includes(row.phase));
  }
  function issueLabel(row,batch){
    return batch.rows.filter(r=>r.kind===row.kind).length>1?row.kind+' · '+row.url.split('/').filter(Boolean).pop():row.kind;
  }
  function pendingChecks(state){
    const batch=state.auto?.batch;
    return state.running||batch?.running||batch?.paused?0:(state.auto?.counts?.checking||0);
  }
  function checkHint(state){
    const count=pendingChecks(state);
    if(!count)return '';
    const error=state.auto?.batch?.screen_error||'';
    const companion=/no companion is accepting connections|open or restart the media library companion/i.test(error);
    return count.toLocaleString()+(count===1?' photo needs':' photos need')+' duplicate checks before Set matching. '+
      (companion?'Open Media Library, then choose Check duplicates.':'Choose Check duplicates in Downloads.');
  }
  function updateBadge(state){
    setIntakeStatus(dialog.open?job:badgeJob,state);
    const batch=state.auto?.batch,dupes=state.auto?.pairs||0;
    const active=batch?.rows.find(r=>r.phase==='Checking');
    const issues=sourceIssues(batch);
    const verification=batch?.running&&batch.rows.find(r=>r.phase==='Checking'&&r.detail?.startsWith('Verification required in Workbench Edge'));
    if(verification){
      const key='workbench-verification:'+batch.token+':'+verification.url;
      if(!sessionStorage.getItem(key)){sessionStorage.setItem(key,'1');toast(verification.detail)}
    }
    const summary=issues.map(r=>issueLabel(r,batch)+' · '+(r.issue||r.detail||r.phase)).join('\n');
    open.title=summary||batch?.error||checkHint(state)||batch?.screen_error||'Open Downloads';
    for(const row of issues){
      const key='workbench-source-warning:'+batch.token+':'+row.url;
      if(!sessionStorage.getItem(key)){
        sessionStorage.setItem(key,'1');
        toast(issueLabel(row,batch)+' · '+(row.issue||row.detail||row.phase));
      }
    }
    open.textContent=verification?'Downloads · Verification required':issues.length?'Downloads · '+issues.length+(issues.length===1?' source needs attention':' sources need attention'):
      !batch?.error&&pendingChecks(state)?'Downloads · '+pendingChecks(state).toLocaleString()+' awaiting checks':
      batch?.error||batch?.screen_error?'Downloads · Needs attention':
      batch?.running&&batch.screen?'Checking duplicates · '+batch.screen:
      batch?.running?'↓ '+(active?.kind||'Starting')+' · '+(active?.checked||0)+' checked':
      batch?.paused?'Downloads · Paused':
      dupes?'Downloads · '+dupes+' possible duplicates':
      'Downloads…';
  }
  function sourceProgress(r){
    if(r.phase==='Waiting')return null;
    const fmt=n=>Number(n).toLocaleString();
    const done=r.phase==='Finished'||r.phase==='Needs attention';
    const page=r.page||0;
    const first=r.from_page||1;
    const total=page?r.page_total:r.estimate;
    const complete=page?Math.max(0,page-first):r.posts||0;
    const span=page?total-first+1:total;
    const quickGallery=r.kind==='TWPornstars'&&r.scan==='Quick check';
    const known=total>0&&span>0&&complete<span&&!quickGallery;
    const percent=done?100:known?Math.min(99,Math.floor(100*complete/span)):null;
    let caption='';
    if(r.kind==='Picazor')caption=fmt(r.checked||0)+' gallery items checked';
    else if(page){
      caption='Page '+fmt(page)+(total>=page?' of '+(r.kind==='SocialMediaGirls'&&!done?'≈':'')+fmt(total):'');
      if(first>1)caption+=' · started on page '+fmt(first);
    }else if(r.feed==='reels')caption='Reels · '+fmt(r.posts||0)+' posts and reels checked';
    else if(r.posts!==undefined||r.estimate)caption=fmt(r.posts||0)+(!done&&known?' of ≈'+fmt(total):'')+' posts checked';
    else if(!done&&r.phase==='Checking')caption='Finding posts';
    if(!caption)return null;
    const panel=el('div',undefined,'ad-progress');
    const line=el('div',undefined,'ad-progress-line');
    const info=[caption];
    if(!known&&!done&&r.profile_total&&r.feed!=='reels')info.push('Profile total ≈'+fmt(r.profile_total));
    if(r.photos||r.videos)info.push(fmt(r.photos||0)+(r.photos===1?' photo':' photos')+' · '+fmt(r.videos||0)+(r.videos===1?' video':' videos'));
    if(!done&&r.eta&&known&&r.phase==='Checking'){
      const m=Math.ceil(r.eta/60);
      info.push('About '+(m>=60?Math.floor(m/60)+'h '+m%60+'m':m+' min')+' left in this check');
    }
    line.append(el('span',info.join(' · ')));
    if(percent!==null)line.append(el('strong',percent+'%'));
    const bar=el('progress');
    bar.max=100;
    if(percent!==null)bar.value=percent;
    bar.setAttribute('aria-label',r.kind+' '+caption);
    panel.append(line);
    if(percent!==null||r.phase==='Checking')panel.append(bar);
    return panel;
  }
  function autoPresent(state){
    const a=state.auto||{},sources=a.sources||[],batch=a.batch;
    resumeToken=batch?.paused?batch.token:'';
    const key=JSON.stringify([job,sources,state.running]);
    if(key!==autoKey){
      const initial=autoKey===undefined;
      autoKey=key;
      let choice=selectedUrls();
      const previous=sourceChecks().map(c=>c.dataset.url);
      if(initial){
        try{choice=JSON.parse(localStorage.getItem('auto-source-picks-'+job))}catch{}
        if(!Array.isArray(choice))choice=sources.map(s=>s.url);
      }
      autoSelect.replaceChildren(allLabel);
      autoSelect.hidden=!sources.length;
      savedList.replaceChildren();
      for(const s of sources){
        const label=s.kind+' · '+s.url.split('/').filter(Boolean).pop();
        const box=el('input'),chip=el('label');
        box.type='checkbox';box.dataset.url=s.url;
        box.checked=choice.includes(s.url)||(!initial&&!previous.includes(s.url));
        box.onchange=()=>setChecks(true);
        chip.title=s.url;chip.append(box,el('span',label));autoSelect.append(chip);
        const line=el('div',undefined,'dl-run');
        const edit=button('Edit',()=>{autoUrl.value=s.url;autoPaths.value=s.archives.join('\n');autoUrl.focus()});
        const remove=button('Remove',()=>autoAction('auto-save',{url:s.url,remove:true}));
        edit.disabled=remove.disabled=state.running;
        const name=el('strong',label);name.title=s.url;
        name.append(document.createTextNode(' · '+Number(s.photo_count||0).toLocaleString()+(s.photo_count===1?' image':' images')));
        if(s.photo_count&&Number.isInteger(s.shared_files)){
          const shared=el('span',' · '+s.shared_files.toLocaleString()+' exact repeats across sources','muted');
          shared.title='Identical photo files also found at another saved source in this collection. Reposts within one source count once. Different crops, quality and watermarks can change the file.';
          name.append(shared);
        }
        line.append(name,el('span',s.archives.length?s.archives.length+' linked archives':'Workbench history','muted'),edit,remove);
        savedList.append(line);
      }
      if(!initial)setChecks(true);
      if(initial){autoSources.open=!sources.length&&!state.running&&!state.threads?.length;autoMedia.value=batch?.mode||'photos'}
    }
    autoBox.dataset.phase=batch?.running?'running':batch?.paused?'paused':'idle';
    const issues=sourceIssues(batch);
    const needsAttention=issues.length||batch?.error||batch?.screen_error;
    autoPhase.setAttribute('aria-live','polite');
    autoPhase.textContent='Auto-download'+(needsAttention?(batch?.running?' · Running with issues':batch?.paused?' · Paused with issues':' · Incomplete'):batch?.running?(batch.screen?' · Checking duplicates':' · Running'):batch?.paused?' · Paused':batch?' · Last run':'');
    autoPause.hidden=!batch?.running;
    autoPause.disabled=!!batch?.pausing;
    autoPause.textContent=batch?.pausing?'Pausing…':'Pause';
    autoResume.hidden=!resumeToken;
    autoResume.disabled=!!state.running;
    autoRun.textContent=resumeToken?'Start new check':'Download new';
    autoRun.classList.toggle('primary',!resumeToken);
    autoRun.hidden=!!batch?.running;
    autoAdd.disabled=allSources.disabled=autoMedia.disabled=scanMode.disabled=state.running;
    scanMode.hidden=!!batch?.running;
    for(const box of sourceChecks())box.disabled=state.running;
    setChecks();
    autoReview.hidden=!a.counts?.pending&&!a.counts?.grouped;
    skipped.hidden=!a.counts?.skipped;
    const checking=a.counts?.checking||0;
    autoMatch.hidden=autoReview.hidden||!!(state.running||batch?.running||batch?.paused||checking||a.pairs||a.counts?.duplicate||batch?.screen_error);
    pairReview.hidden=!a.pairs&&!a.undo;
    pairReview.textContent=a.pairs?'Review duplicates ('+a.pairs+')':'Duplicate history / Undo';
    screenAgain.hidden=!!state.running||(!checking&&!a.counts?.pending)||!!resumeToken;
    screenAgain.dataset.saved=checking?'no':'yes';
    screenAgain.textContent=checking?'Check duplicates ('+checking+')':'Recheck saved photos';
    screenAgain.title=checking?'Check new downloads':'Compare unassigned downloads across all batches with saved photos and Sets. No files will move.';
    if(a.legacy&&checking&&!state.running&&!resumeToken&&!autoBusy&&dialog.open&&!autoAlert.textContent)runChecks();
    autoSummary.replaceChildren();
    if(batch){
      const sums=k=>batch.rows.reduce((n,r)=>n+r[k],0);
      const totals=el('div',undefined,'dl-metrics');
      totals.append(metric('Media checked',sums('checked'),''),metric('New files',sums('saved'),'ok'),metric('Already known',sums('known'),''),metric('Failed',sums('failed'),'warn'));
      if(issues.length){
        const alert=el('p',issues.map(r=>issueLabel(r,batch)+' · '+(r.issue||r.detail||r.phase)).join(' | '),'dl-note');
        alert.setAttribute('role','note');
        autoSummary.append(alert);
        if(sums('failed')&&!state.running&&!resumeToken){
          autoSummary.append(el('p','Progress tracks the scan. The failed count includes individual files from all sources. Saved photos are available for review.','dl-caption'));
        }
        const retryable=issues.filter(r=>r.phase==='Stopped'||r.failed_posts!==0);
        if(retryable.length<issues.length)
          autoSummary.append(el('p','Some forum items need review but have no failed posts to retry. See the download failure report and archive.','dl-caption'));
        if(!state.running&&!resumeToken&&retryable.length&&retryable.every(r=>sources.some(s=>s.url===r.url)))
          autoSummary.append(button('Retry affected sources',()=>autoAction('auto-start',{retry:batch.token})));
      }
      autoSummary.append(totals);
      if(resumeToken){
        const remaining=batch.rows.filter(r=>['Paused','Checking','Waiting'].includes(r.phase)).map(r=>r.kind);
        autoSummary.append(el('p',remaining.length?'Resume continues '+remaining.join(', ')+' · '+(batch.mode==='photos'?'Photos only':'Photos and videos')+'. Workbench may recheck the listing. It skips files already saved and keeps your selections.':'Resume continues the duplicate check.','dl-caption'));
      }
      for(const source of batch.rows){
        // A stopped worker can leave its last live phase and ETA in the saved row.
        const inactive=!batch.running&&source.phase==='Checking';
        const r=inactive?{...source,phase:batch.error?'Interrupted':batch.paused?'Paused':'Stopped',detail:''}:source;
        const row=el('div',undefined,'ad-source'),text=el('div');
        const t=!inactive&&state.threads?.find(t=>t.url===r.url&&t.phase==='running');
        const detail=t?t.posts+' posts indexed · '+t.images?.remaining+' media remaining':r.detail;
        const label=el('strong',r.kind);label.title=r.url;
        const phase=el('span',r.phase,'dl-phase');
        phase.dataset.state=r.phase;
        text.append(label,el('p',[r.scan,detail,r.failed_posts&&r.failed_posts+(r.failed_posts===1?' failed post':' failed posts'),r.restart_note,r.issue,r.filtered&&r.filtered+' filtered',r.silent&&r.silent+' for audio review',r.other_links&&r.other_links+' other links'].filter(Boolean).join(' · '),'dl-caption'));
        row.append(text,el('span',r.checked+' checked · '+r.saved+' new'+(r.failed?' · '+r.failed+' failed':'')),phase);
        const meter=sourceProgress(r);
        if(meter)row.append(meter);
        autoSummary.append(row);
      }
      if(batch.error)autoSummary.append(el('p',batch.error,'dl-note'));
    }else autoSummary.append(el('p','First run checks all posts. Repeat runs overlap the last check. Possible duplicates are held for comparison.','dl-caption'));
    if(!screenAgain.hidden&&checkHint(state))autoSummary.prepend(el('p',checkHint(state),'dl-note'));
    if(batch?.screen||checking)autoSummary.append(el('p',[
      batch?.screen?'Duplicate check · '+batch.screen:'',
      checking&&(screenAgain.hidden||!pendingChecks(state))?checking+' photos waiting for comparison':'',batch?.screen_error
    ].filter(Boolean).join(' · '),'dl-note'));
    updateBadge(state);
  }
  document.addEventListener('review-post-duplicates',()=>openDuplicateReview(true));
  async function openDuplicateReview(fromPost=false){
    const requested=fromPost===true?data?.job:job;
    const modal=el('dialog',undefined,'ad-duplicate-review');
    modal.setAttribute('aria-label','Auto-download duplicates');
    const frame=el('iframe');
    frame.title='Auto-download duplicate review';
    frame.dataset.autoReviewJob=requested;
    const loading=el('div',undefined,'dl-header');
    const message=el('p','Opening duplicate review…');
    loading.append(message,button('Back to Downloads',()=>modal.close()));
    let timer;
    function onMessage(event){
      if(event.origin!==location.origin||event.source!==frame.contentWindow)return;
      if(event.data==='auto-review-ready'){
        clearTimeout(timer);loading.remove();frame.focus();
      }
      if(event.data==='auto-review-complete')toast('Duplicate review complete. Choose Auto-match cleared photos in Downloads.');
      if(['auto-review-complete','auto-review-close'].includes(event.data))modal.close();
    }
    modal.onclose=()=>{
      clearTimeout(timer);
      window.removeEventListener('message',onMessage);
      modal.remove();
      if(fromPost===true && data?.job===requested){watchBadge();task(()=>refresh())}
      else refreshDownloads();
    };
    window.addEventListener('message',onMessage);
    modal.append(loading);document.body.append(modal);modal.showModal();
    timer=setTimeout(()=>{message.textContent='Review is taking longer than expected. Return to Downloads to retry.'},12000);
    try{
      // The Suite proxy only permits the shell to frame a Workbench URL.
      // Use the trusted local template in this document's origin and CSP.
      const {screen}=await api('auto-review-screen',{job:requested});
      if(!modal.open)return;
      if(requested!==data?.job){modal.close();return}
      if(!screen)throw Error('Reopen Downloads and try again.');
      frame.srcdoc=screen;
      modal.append(frame);
    }catch(e){clearTimeout(timer);message.textContent=e.message}
  }
  const inbox=el('dialog',undefined,'downloads ad-inbox');
  inbox.setAttribute('aria-label','Skipped downloads');
  const inboxTop=el('header',undefined,'dl-header'),inboxBody=el('div',undefined,'dl-body');
  const grid=el('div',undefined,'ad-grid'),inboxNote=el('p','','dl-note'),inboxTools=el('div',undefined,'dl-actions');
  let inboxOffset=0;
  const picked=()=>Array.from(grid.querySelectorAll('input:checked'),e=>e.value);
  const restore=button('Restore to Groups',()=>loadInbox('pending'),'primary');
  const prev=button('Previous',()=>{inboxOffset-=48;loadInbox()});
  const nextPage=button('Next',()=>{inboxOffset+=48;loadInbox()});
  const all=button('Select page',()=>{const inputs=[...grid.querySelectorAll('input')],on=inputs.some(i=>!i.checked);for(const i of inputs)i.checked=on;selection()});
  function selection(){restore.disabled=!picked().length}
  inboxTop.append(el('h2','Skipped downloads'),button('Close',()=>inbox.close()));
  inboxTools.append(all,restore,prev,nextPage);
  inboxBody.append(inboxTools,inboxNote,grid);inbox.append(inboxTop,inboxBody);
  inbox.onclose=()=>{autoSeq++;grid.replaceChildren();inbox.remove();refreshDownloads()};
  function openInbox(){inboxOffset=0;if(!inbox.open){document.body.append(inbox);inbox.showModal()}loadInbox()}
  async function loadInbox(decision){
    const seq=++autoSeq;
    const ids=picked();
    for(const b of inboxTools.children)b.disabled=true;
    try{
      const result=await api('auto-review',{job,tab:'skipped',offset:inboxOffset,decision,ids});
      if(seq!==autoSeq||!inbox.open)return;
      if(!result.rows.length&&inboxOffset){inboxOffset-=48;return loadInbox()}
      grid.replaceChildren();
      inboxNote.textContent=(result.rows.length?(inboxOffset+1)+'–'+(inboxOffset+result.rows.length):'No files')+
        ' skipped · Restore photos to their original posts in Groups.';
      for(const r of result.rows){
        const card=el('article'),label=el('label'),box=el('input');
        box.type='checkbox';box.value=r.id;box.onchange=selection;
        label.append(box,document.createTextNode([r.kind,r.date,'#'+r.post+' · '+r.position].filter(Boolean).join(' · ')));
        const url='/api/organizer/auto-file?'+new URLSearchParams({id:r.id,job,token:TOKEN});
        const media=el(r.video?'video':'img');
        if(r.video){media.controls=true;media.preload='metadata';card.append(media)}
        else{media.loading='lazy';media.alt='Preview '+r.kind+' '+r.post;const link=el('a');link.href=url;link.target='_blank';link.rel='noopener noreferrer';link.append(media);card.append(link)}
        media.src=url;card.append(label);grid.append(card);
      }
      all.disabled=!result.rows.length;nextPage.disabled=!result.more;prev.disabled=!inboxOffset;selection();
      inbox.scrollTop=0;
    }catch(e){inboxNote.textContent=e.message;selection()}
  }
  async function watchBadge(wasRunning=false){
    clearTimeout(badgeTimer);
    if(dialog.open||!data?.job)return;
    const requested=data.job;
    try{
      const state=await api('download-status',{job:requested});
      if(dialog.open||requested!==data?.job)return;
      updateBadge(state);
      if(state.auto?.batch?.running)badgeTimer=setTimeout(()=>watchBadge(true),3000);
      else if(wasRunning)await refresh();
    }catch{badgeTimer=setTimeout(()=>watchBadge(wasRunning),10000)}
  }
  function present(state) {
    autoPresent(state);
    clearTimeout(timer);
    hero.hidden=false;
    if (dashboardKey===undefined) {
      pilot.open=!state.running && !state.threads?.length && !state.auto?.sources?.length;
      if (state.running) archivePanel.open=false;
    }
    const completed=workerRunning && !state.running;
    workerRunning=state.running;
    recover.disabled=exclude.disabled=recovering || workerRunning || !recoverySelection.size;
    excludedList.hidden=!state.excluded_count;
    excludedList.textContent='Excluded from recovery ('+(state.excluded_count || 0)+')';
    if(completed && sourceReport && dialog.open)loadSourceReport();
    reviewVideos.hidden = !state.held_videos;
    reviewVideos.textContent = 'Review held videos ('+(state.held_videos || 0)+')';
    if(retryStarted) {
      retryNote.hidden=false;
      if(state.running) {
        const elapsed=Math.max(0,Math.floor((Date.now()-retryStarted)/1000));
        retryNote.replaceChildren(el('progress'),' Checking one saved video · '+elapsed+'s');
      } else {
        retryStarted=0;
        retryNote.textContent=[state.message,state.held_videos?'Open Review held videos to check the result.':''].filter(Boolean).join(' ');
      }
    }
    dashboard(state);
    hero.hidden=!!state.auto?.sources?.length && !state.threads?.length && (!state.running||!!state.auto?.batch?.running);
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
      archive_review:'Archive entry needs review', unsupported:'Unsupported source', review_streams:'Held for video review',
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
    watchBadge();
    clearTimeout(timer);
    clearTimeout(previewTimer);
    previewSeq++;
    const groups=dialog.returnValue==='groups';
    const matches=dialog.returnValue==='matches';
    dialog.returnValue='';
    if(job===data?.job){
      if(matches)task(async()=>{
        matchWorkspace.leave();await refresh();
        if(job!==data?.job)return;
        await openAutoSets(undefined,undefined,true);
      });
      else if(groups)task(openDownloadBatch);
      else refresh().catch(e=>toast(e.message));
    }
  });
  const header = el('header',undefined,'dl-header');
  header.append(title,collectionName,button('Videos',()=>openCollectionVideos('Downloads',dialog),'small primary'),close);
  const body = el('div',undefined,'dl-body');
  pilot.className='dl-fold';
  const review = el('div');
  review.append(el('p','Finished photos appear in Posts. Start a comparison batch to review possible copies side by side. It replaces the current duplicate scan. Downloads can continue.'),compare);
  review.className='dl-review';
  review.append(reviewVideos,olderVideos,retryNote);
  body.append(autoBox,hero,progress,otherRuns,failurePanel,pilot,archivePanel,activity,review);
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
      retryStarted=0;
      retryNote.hidden=true;
      resumeToken='';
      autoResume.hidden=autoPause.hidden=true;
      autoKey=undefined;scanMode.value='auto';autoUrl.value=autoPaths.value=autoAlert.textContent='';
      autoSelect.replaceChildren();savedList.replaceChildren();autoSummary.replaceChildren();autoRun.disabled=true;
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
