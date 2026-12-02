function archivePostReviewer(request, current, updateReport, afterClose) {
  const dialog = el('dialog');
  dialog.setAttribute('aria-label','Review matches by post');
  dialog.style.cssText = 'width:min(1480px,95vw);max-height:92vh;overflow:auto';
  const title = el('h2','Review matches by post');
  const controls = el('div',undefined,'row');
  const post = el('select');
  post.setAttribute('aria-label','Post to review');
  const original = el('a','Open original post');
  original.target = '_blank';
  original.rel = 'noreferrer';
  const save = button('Confirm selected',confirm,'primary');
  const close = button('Close',()=>dialog.close());
  controls.append(post,original,save,close);
  const message = el('p','','muted');
  message.setAttribute('role','status');
  const grid = el('div');
  grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,350px),1fr));gap:10px';
  dialog.append(title,controls,message,grid);
  document.body.append(dialog);
  let serial = 0, selections = new Map(), context, saving = false;
  const reviewed = new Set();
  let scopedPosts;
  function endpoint(key,index,side) {
    return '/api/organizer/archive-review-image?'+new URLSearchParams({
      job:context.job,snapshot:context.snapshot,post:post.value,key,index,side,token:TOKEN});
  }
  function photo(url,label) {
    const box = el('div');
    box.style.cssText = 'flex:1;min-width:0';
    const image = el('img');
    image.alt = label;
    image.loading = 'lazy';
    image.style.cssText = 'width:100%;height:clamp(160px,24vh,300px);object-fit:contain;background:#101216';
    image.onerror = () => {
      const retry = button('Retry '+label.toLowerCase(),()=>box.replaceWith(photo(url,label)));
      image.replaceWith(el('p',label+' unavailable','muted'),retry);
    };
    box.append(el('small',label),image);
    image.src = url;
    return box;
  }
  function count() {
    save.disabled = saving || !selections.size;
    save.textContent = 'Confirm '+selections.size+(selections.size===1?' match':' matches');
  }
  async function load() {
    const id = ++serial;
    selections = new Map();
    count();
    grid.replaceChildren();
    original.href = 'https://forums.socialmediagirls.com/posts/'+post.value+'/';
    message.textContent = 'Finding source images for this post…';
    try {
      const result = await request('archive-review-open',{...context,post:post.value});
      if (id!==serial || !dialog.open) return;
      message.textContent = result.note || 'Compare the source with your file. Uncheck any match you want to leave in review.';
      const uses = new Map();
      for (const row of result.items) for (const c of row.copies) uses.set(c.path,(uses.get(c.path)||0)+1);
      for (const row of result.items) {
        const card = el('section',undefined,'match');
        card.style.cssText = 'display:block;padding:8px;min-width:0;overflow-wrap:anywhere';
        const label = el('label'), check = el('input');
        check.type = 'checkbox';
        check.setAttribute('aria-label','Confirm '+row.key);
        const single = row.copies.length===1;
        check.checked = single && uses.get(row.copies[0].path)===1;
        if(check.checked) selections.set(row.key,0);
        label.append(check,' ',row.order.length?'#'+row.order.join('.')+' · '+row.key:row.key);
        card.append(label);
        const pair = el('div');
        pair.style.cssText = 'display:flex;gap:6px;margin:6px 0';
        const source = el('div');
        source.style.cssText='flex:1;min-width:0';
        if (row.source==='thumbnail') source.append(photo(endpoint(row.key,0,'source'),'Source'));
        else if (row.source==='source') source.append(button('Load source image',()=>source.replaceChildren(photo(endpoint(row.key,0,'source'),'Source'))));
        else source.append(el('small','Source preview unavailable'));
        const local = el('div');
        local.style.cssText='flex:1;min-width:0';
        pair.append(source,local);
        const choice = el('select');
        choice.setAttribute('aria-label','Local file for '+row.key);
        choice.add(new Option('Choose a local file',''));
        row.copies.forEach((copy,n)=>choice.add(new Option(copy.path,String(n))));
        choice.style.maxWidth='100%';
        choice.hidden=single;
        choice.value=single?'0':'';
        const filename=el('small');
        function showFile() {
          const index=choice.value;
          if (index==='') {
            check.checked=false;
            local.replaceChildren(el('small','Choose a local file below'));
            filename.textContent='';
          } else {
            const copy=row.copies[Number(index)];
            local.replaceChildren(photo(endpoint(row.key,index,'local'),'Local'));
            filename.textContent=(copy.quarantined?'In quarantine · ':'')+copy.path.split(/[\\/]/).pop();
          }
          check.disabled=index==='';
          if (check.checked) selections.set(row.key,Number(index)); else selections.delete(row.key);
          count();
        }
        choice.onchange=()=>{check.checked=choice.value!=='';showFile();};
        check.onchange=()=>{if(check.checked) selections.set(row.key,Number(choice.value)); else selections.delete(row.key);count();};
        showFile();
        card.append(pair,choice,filename);
        grid.append(card);
      }
      count();
    } catch(e) {if(id===serial) message.textContent=e.message;}
  }
  async function confirm() {
    if (saving || !selections.size) return;
    saving=true;
    save.disabled=post.disabled=close.disabled=true;
    grid.inert=true;
    try {
      const items=Array.from(selections,([key,index])=>({key,index}));
      const result=await request('archive-review-confirm',{...context,post:post.value,selections:items});
      if (current().job===context.job) updateReport(result);
      toast(items.length+' archive matches confirmed.');
      const previous = Array.from(post.options,o=>o.value);
      reviewed.add(post.value);
      const start = previous.indexOf(post.value)+1;
      const next = [...previous.slice(start),...previous.slice(0,start-1)]
        .find(id=>!reviewed.has(id) && visibleGroups(result).some(g=>g.post===id));
      if (next && current().job===context.job) {
        fillPosts(result,next);
        load();
      } else dialog.close();
    } catch(e) { message.textContent=e.message; }
    finally {saving=false;post.disabled=close.disabled=grid.inert=false;count();}
  }
  dialog.oncancel=e=>{if(saving)e.preventDefault();};
  dialog.onclose=()=>{serial++;grid.replaceChildren();afterClose();};
  post.onchange=load;
  function visibleGroups(report) {
    const groups=report.groups || [];
    return scopedPosts ? groups.filter(g=>report.source_posts?.includes(g.post)) : groups;
  }
  function fillPosts(report,preferred) {
    const groups=visibleGroups(report);
    post.replaceChildren(...groups.map(g=>new Option('Post '+g.post+' · '+g.count+' to review',g.post)));
    if (groups.some(g=>g.post===preferred)) post.value=preferred;
  }
  return {isOpen:()=>dialog.open,open(preferred,sourceOnly=false) {
    const {job,report}=current();
    scopedPosts=sourceOnly;
    if(!report || !visibleGroups(report)?.length)return;
    reviewed.clear();
    context={job,snapshot:report.snapshot};
    fillPosts(report,preferred);
    dialog.showModal();
    load();
  }};
}
