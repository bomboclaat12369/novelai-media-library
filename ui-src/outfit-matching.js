// On-demand local Outfit / Photoshoot retrieval for standalone and import queues.
(() => {
  const root=document.getElementById('nai-media-host')?.shadowRoot;if(!root)return;
  const style=document.createElement('style');style.textContent=`
    .naiMatchWrap{position:fixed;inset:0;z-index:2147483647;background:#000b;display:grid;place-items:center;padding:20px;color:#eee;font:13px system-ui}
    .naiMatchDialog{width:min(1220px,96vw);max-height:92vh;overflow:auto;background:#12162d;border:1px solid #58506c;border-radius:12px;padding:18px;box-sizing:border-box}
    .naiMatchHead{display:flex;gap:12px;align-items:center;margin-bottom:12px}.naiMatchHead strong{flex:1;font-size:18px}
    .naiMatchWrap button,.naiMatchWrap select{color:#eee;background:#292644;border:1px solid #605878;border-radius:6px;padding:8px;cursor:pointer}.naiMatchWrap button:disabled{opacity:.5;cursor:default}
    .naiMatchQuery{display:flex;gap:14px;align-items:center;margin-bottom:12px}.naiMatchQuery img{width:105px;height:130px;object-fit:contain;background:#080a13}.naiMatchQuery select{max-width:55vw}
    .naiMatchStatus{white-space:pre-wrap;margin:10px 0;color:#cec9e6}.naiMatchGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}
    .naiMatchMode{margin:0 0 12px;padding:10px 12px;background:#1c203a;border-radius:8px}.naiMatchMode label{display:flex;align-items:center;gap:10px;font-weight:600;white-space:nowrap}.naiMatchMode select{width:auto;min-width:170px;flex:0 0 auto}.naiMatchMode p{margin:7px 0 0;line-height:1.4}
    .naiMatchCard{min-width:0;background:#1c203a;border:1px solid #49445f;border-radius:8px;padding:9px}.naiMatchCard h3{font-size:13px;margin:0 0 8px;overflow-wrap:anywhere}
    .naiMatchImages{display:grid;grid-template-columns:1fr 1fr;gap:4px}.naiMatchImages img{width:100%;height:90px;object-fit:contain;background:#090b18;cursor:zoom-in}.naiMatchImages img:first-child{grid-column:1/-1;height:205px}.naiMatchCard button{width:100%;margin-top:8px}
    .naiMatchFoot{display:flex;gap:12px;align-items:center;margin-top:14px;flex-wrap:wrap}.naiMatchNote{font-size:12px;color:#aba6c3}.naiMatchZoom{position:fixed;inset:0;background:#000e;z-index:2147483647;display:flex;align-items:center;justify-content:center;cursor:zoom-out}.naiMatchZoom img{max-width:96vw;max-height:94vh;object-fit:contain}
    .naiMatchCrop{position:fixed;inset:0;z-index:2147483647;background:#080a16f5;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:16px;box-sizing:border-box}.naiMatchCrop canvas{max-width:90vw;max-height:70vh;width:auto;height:auto;touch-action:none;cursor:crosshair}.naiMatchCropTools{display:flex;gap:10px}.naiMatchWrap [hidden]{display:none!important}
  `;root.append(style);
  const request=(path,body,{timeout=30000}={})=>new Promise((resolve,reject)=>GM_xmlhttpRequest({method:body?'POST':'GET',url:'http://127.0.0.1:8765'+path,headers:{'Content-Type':'application/json',Origin:'https://novelai.net'},data:body?JSON.stringify(body):null,timeout,onload:r=>{try{const v=JSON.parse(r.responseText);if(r.status<200||r.status>=300)throw Error(v.error||'Set search failed');resolve(v);}catch(e){reject(e);}},onerror:()=>reject(Error('Could not reach companion.')),ontimeout:()=>reject(Error('Companion did not respond. Retry search.'))}));
  const make=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)el.textContent=text;return el;};
  const originalBlob=id=>new Promise((resolve,reject)=>GM_xmlhttpRequest({method:'GET',url:'http://127.0.0.1:8765/api/media/'+encodeURIComponent(id)+'/original',responseType:'blob',timeout:120000,onload:r=>r.status===200?resolve(r.response):reject(Error('Original image is unavailable.')),onerror:()=>reject(Error('Could not load original image.')),ontimeout:()=>reject(Error('Image loading timed out.'))}));
  async function draftImage(url){
    const blob=url.startsWith('http://127.0.0.1:8765/api/media/')?await originalBlob(url.split('/').at(-2)):await (await fetch(url)).blob();
    const bitmap=await createImageBitmap(blob);
    try{const scale=Math.min(1,1024/Math.max(bitmap.width,bitmap.height)),canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/jpeg',.94).split(',')[1];}finally{bitmap.close();}
  }
  root.naiOutfitRequest=request;
  root.naiMatchingPreferences=async(owner,mode)=>{
    const health=await request('/api/health');if(!health.photoshoot_matching)throw Error('Restart the companion to enable Photoshoot matching, then reopen this window.');
    return mode?request('/api/sets/matching-preferences',{character_id:owner,mode}):request('/api/sets/matching-preferences?character_id='+encodeURIComponent(owner));
  };
  root.naiMatchingModeControl=()=>{
    const element=make('div','naiMatchMode'),label=make('label','','Match by'),select=make('select'),help=make('p','naiMatchNote');select.setAttribute('aria-label','Matching mode');
    for(const [value,text] of [['outfit','Outfit'],['photoshoot','Photoshoot']]){const option=make('option','',text);option.value=value;select.append(option);}
    label.append(select);element.append(label,help);
    const update=value=>{select.value=value;help.textContent=value==='photoshoot'?'Prioritizes the setting and surrounding details, with outfit similarity as supporting evidence. Use the full image when possible. Saved for this person.':'Prioritizes clothing and outfit details. Saved for this person.';};update('outfit');
    return {element,select,update};
  };
  root.naiOutfitOriginal=originalBlob;
  root.naiOutfitRefreshLibrary=async()=>{
    const lib=await request('/api/library'),grid=root.getElementById('grid'),scroll=grid?.scrollTop||0;
    root.naiRenderNormalGrid?.(lib);root.naiSetsApplyLibrary216?.(lib);root.naiRefreshSelectedMetadata?.();
    requestAnimationFrame(()=>{if(grid)grid.scrollTop=scroll;});return lib;
  };
  root.naiFindMatchingSets=async({queries,onChoose,onDiscard,canDiscard=()=>true,chooseLabel='Use this Set',initialHeld=false}={})=>{
    queries=(queries||[]).filter(q=>q?.media_type==='image'||q?.video_frame_id);
    if(!queries.length){alert('Choose an image or a saved video frame to find matching Sets.');return;}
    const wrap=make('div','naiMatchWrap'),dialog=make('div','naiMatchDialog');dialog.setAttribute('role','dialog');dialog.setAttribute('aria-label','Find matching Sets');dialog.setAttribute('aria-modal','true');wrap.append(dialog);
    const head=make('div','naiMatchHead'),title=make('strong','', 'Find matching Sets'),close=make('button','','Close');head.append(title,close);dialog.append(head);
    const queryRow=make('div','naiMatchQuery'),queryPreview=make('img'),queryControls=make('div'),select=make('select');select.setAttribute('aria-label','Image to match');
    queryPreview.tabIndex=0;queryPreview.setAttribute('role','button');queryPreview.setAttribute('aria-label','View reference image fullscreen');queryPreview.title='View reference image fullscreen';queryPreview.style.cursor='zoom-in';
    queries.forEach((q,i)=>{const o=make('option','',q.original_name||'Image '+(i+1));o.value=i;select.append(o);});
    const modeControl=root.naiMatchingModeControl(),mode=modeControl.select,downloadNote=make('p','naiMatchNote');dialog.append(modeControl.element);
    const manual=make('button','','Search manually'),run=make('button','','Find matching Sets'),crop=make('button','','Focus on outfit'),resetCrop=make('button','','Use full image');resetCrop.hidden=true;run.style.marginLeft='8px';crop.style.marginLeft='8px';queryControls.append(select,run,manual,crop,resetCrop,downloadNote);
    const discard=make('button','naiMatchDiscard','Discard image');discard.type='button';discard.title='Discard only the displayed upload and return to Rapid Review. Original source files are kept.';discard.style.cssText='margin-left:8px;background:#532c38;border-color:#a96073;color:#ffe1e7';downloadNote.before(discard);
    const examples=[],addExample=make('button','','Use current image as an extra example'),exampleList=make('div','naiMatchNote');
    if(queries.length>1){queryControls.append(addExample,exampleList);exampleList.textContent='Optional: choose images of the same outfit, then add them as examples. Up to five images total.';}
    queryRow.append(queryPreview,queryControls);dialog.append(queryRow);
    const destination=root.naiSetDestination(initialHeld);
    dialog.append(destination);
    const status=make('div','naiMatchStatus');status.setAttribute('role','status');const progress=make('progress');progress.style.cssText='width:100%;min-height:12px;accent-color:#8e85ff';progress.setAttribute('aria-label','Visual search progress');progress.hidden=true;const grid=make('div','naiMatchGrid'),foot=make('div','naiMatchFoot'),more=make('button','','Show more matches');more.hidden=true;
    foot.append(more,make('span','naiMatchNote','Closest suggestions, not confirmed matches. An absent result does not prove there is no existing Set.'));
    const individualSection=make('section','naiIndividualSection'),individualTitle=make('h3','','Matching individual images'),individualNote=make('p','naiMatchNote','Images not in a Set, including Main, Review and Purgatory. Select the same outfit to group them.'),individualGrid=make('div','naiMatchGrid'),individualMore=make('button','','Show more individual images'),compose=make('div','naiMatchFoot'),setName=make('input'),targetSet=make('select'),create=make('button','','Create Set with selected images'),createNote=make('p','naiMatchNote');
    setName.placeholder='New Set name';setName.setAttribute('aria-label','New matching Set name');targetSet.setAttribute('aria-label','Set for matching individual images');setName.style.cssText='padding:9px;min-width:220px;background:#161a32;color:white;border:1px solid #605878;border-radius:6px';
    compose.append(setName,targetSet,create);individualSection.append(individualTitle,individualNote,individualGrid,individualMore,compose,createNote);individualSection.hidden=true;
    dialog.append(status,progress,make('h3','','Matching Sets'),grid,foot,individualSection);root.append(wrap);
    let closed=false,busy=false,discarding=false,ready=false,results=[],shown=0,query=queries[0],cropData=null,cropLayer=null,previousFocus=root.activeElement,individualResults=[],individualShown=0,selectedIndividuals=new Set(),jobId=null,querySets=[],savedMode='outfit';
    manual.onclick=()=>root.naiManualSearch({query,initialHeld:destination.value==='under_review',onChoose:async(id,current,choice)=>{await onChoose(id,current,choice);finish();}});
    function updateMode(value){savedMode=value;modeControl.update(value);crop.textContent=value==='photoshoot'?'Focus on details':'Focus on outfit';downloadNote.textContent=value==='photoshoot'?'Local processing. First Photoshoot search downloads a 331 MB scene model and builds a reusable scene index. The existing outfit model is also used. Your images stay on this PC.':'Local processing. First use downloads a 355 MB outfit model and indexes images. Later searches reuse the cache.';individualNote.textContent='Images not in a Set, including Main, Review and Purgatory. Select images from the same '+(value==='photoshoot'?'shoot':'outfit')+' to group them.';if(!examples.length)exampleList.textContent='Optional: add up to four extra images from the same '+(value==='photoshoot'?'shoot':'outfit')+' to help the search.';}
    async function loadMode(){ready=false;run.disabled=mode.disabled=select.disabled=crop.disabled=resetCrop.disabled=true;try{const pref=await root.naiMatchingPreferences(query.character_id);updateMode(pref.mode);ready=true;}catch(e){status.textContent=e.message;}finally{if(!closed){run.disabled=mode.disabled=crop.disabled=resetCrop.disabled=!ready;select.disabled=false;}}}
    mode.onchange=async()=>{if(busy||!ready)return;busy=true;run.disabled=mode.disabled=select.disabled=true;try{const pref=await root.naiMatchingPreferences(query.character_id,mode.value);updateMode(pref.mode);cropData=null;resetCrop.hidden=true;preview();}catch(e){mode.value=savedMode;status.textContent=e.message;return;}finally{busy=false;run.disabled=mode.disabled=select.disabled=false;}if(!closed)run.click();};
    function paintExamples(){exampleList.replaceChildren();for(const example of examples){const remove=make('button','',example.original_name+' ×');remove.title='Remove matching example';remove.onclick=()=>{examples.splice(examples.indexOf(example),1);paintExamples();};exampleList.append(remove);}if(examples.length)exampleList.append(make('p','','Search combines the current image with these examples. Click Find matching Sets to run it.'));}
    addExample.onclick=()=>{if(busy)return;if(examples.some(q=>q.id===query.id))return;if(examples.length>=4)return alert('Use at most four extra examples.');examples.push(query);paintExamples();};
    const finish=()=>{if(discarding)return;closed=true;dialog.querySelector('.naiMatchZoom')?.click();cropLayer?.remove();wrap.remove();document.removeEventListener('keydown',escape,true);if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true});};
    const escape=e=>{if(root.querySelector('.naiManualSearchWrap'))return;if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();const zoom=dialog.querySelector('.naiMatchZoom');if(zoom){zoom.click();return;}if(cropLayer){cropLayer.remove();cropLayer=null;crop.focus();}else finish();}};document.addEventListener('keydown',escape,true);
    close.onclick=finish;wrap.onclick=e=>{if(e.target===wrap)finish();};
    function preview(){query=queries[Number(select.value)||0];discard.hidden=!onDiscard||!canDiscard(query);queryPreview.removeAttribute('src');queryPreview.alt='Image being matched';if(query.url)queryPreview.src=query.url;else root.naiLoadThumbnail(query.id,queryPreview);}
    queryPreview.onclick=()=>{
      if(discarding)return;
      const current=query,zoom=make('div','naiMatchZoom'),large=make('img'),hint=make('span','naiMatchNote','Loading original…');let url=null;
      large.alt=current.original_name||'Reference image';if(queryPreview.currentSrc)large.src=queryPreview.currentSrc;
      hint.style.cssText='position:absolute;bottom:18px;background:#111b;padding:8px;border-radius:6px';zoom.append(large,hint);dialog.append(zoom);
      const dismiss=()=>{zoom.remove();if(url)URL.revokeObjectURL(url);queryPreview.focus({preventScroll:true});};zoom.onclick=dismiss;zoom.tabIndex=-1;zoom.focus();
      zoom.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();dismiss();}};
      const source=current.url?.startsWith('blob:')?fetch(current.url).then(r=>{if(!r.ok)throw Error('Original image unavailable.');return r.blob();}):originalBlob(current.id);
      source.then(blob=>{if(!zoom.isConnected)return;url=URL.createObjectURL(blob);large.onload=large.onerror=()=>{if(url){URL.revokeObjectURL(url);url=null;}hint.remove();};large.src=url;}).catch(e=>{if(zoom.isConnected){hint.textContent=e.message;hint.setAttribute('role','alert');}});
    };
    queryPreview.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();queryPreview.click();}};
    discard.onclick=async()=>{
      if(discarding||!onDiscard||!canDiscard(query))return;
      discarding=true;const current=query,controls=[...dialog.querySelectorAll('button,input,select')],disabled=controls.map(el=>el.disabled);controls.forEach(el=>el.disabled=true);status.textContent='Discarding current image…';
      try{if(jobId&&busy)await request('/api/sets/match-cancel',{id:jobId}).catch(()=>{});await onDiscard(current);discarding=false;finish();}
      catch(e){discarding=false;controls.forEach((el,i)=>el.disabled=disabled[i]);if(!busy){run.disabled=mode.disabled=crop.disabled=resetCrop.disabled=!ready;select.disabled=false;progress.hidden=true;}discard.hidden=!canDiscard(query);status.textContent=e.message;status.setAttribute('role','alert');}
    };
    select.onchange=async()=>{const owner=query.character_id;individualSection.hidden=true;cropData=null;resetCrop.hidden=true;preview();grid.replaceChildren();results=[];more.hidden=true;if(owner!==query.character_id){examples.length=0;await loadMode();}if(ready)status.textContent='Click Find matching Sets to search with this image.';};
    function paintMore(){
      for(const item of results.slice(shown,shown+5)){
        const card=make('article','naiMatchCard');card.dataset.setId=item.set_id;card.append(make('h3','',item.name+(item.in_purgatory?' · Set Purgatory':'')));
        const images=make('div','naiMatchImages');for(const mid of item.matches){const img=make('img');img.alt='Matching image from '+item.name;img.loading='lazy';img.dataset.matchMid=mid;img.onclick=()=>{if(!img.currentSrc)return;const zoom=make('div','naiMatchZoom'),large=make('img');large.src=img.src;large.alt=img.alt;zoom.append(large);dialog.append(zoom);let originalUrl=null;zoom.onclick=()=>{zoom.remove();if(originalUrl)URL.revokeObjectURL(originalUrl);};originalBlob(mid).then(blob=>{if(zoom.isConnected){originalUrl=URL.createObjectURL(blob);large.src=originalUrl;large.onload=()=>{URL.revokeObjectURL(originalUrl);originalUrl=null;};}}).catch(()=>{});};images.append(img);}card.append(images);
        card.append(make('div','naiMatchNote',item.image_count+' comparison images'));
        const choose=make('button','',chooseLabel);choose.onclick=async()=>{choose.disabled=true;try{await onChoose(item.set_id,query,{held:destination.value==='under_review'});finish();}catch(e){status.textContent=e.message;choose.disabled=false;}};card.append(choose);grid.append(card);for(const img of images.children)root.naiLoadThumbnail(img.dataset.matchMid,img);
      }
      shown=Math.min(results.length,shown+5);more.hidden=shown>=results.length;more.textContent='Show more matches ('+shown+' / '+results.length+')';
    }
    more.onclick=paintMore;
    function paintIndividuals(){
      for(const item of individualResults.slice(individualShown,individualShown+5)){
        const card=make('article','naiMatchCard naiIndividualCard');card.dataset.mediaId=item.media_id;
        const label=make('label'),box=make('input'),caption=make('span','',item.name);box.type='checkbox';box.setAttribute('aria-label','Select '+item.name);label.append(box,caption);card.append(label);
        const img=make('img');img.style.cssText='display:block;width:100%;height:210px;object-fit:contain;background:#090b18';img.alt=item.name;card.append(img,make('p','naiMatchNote',item.placement));individualGrid.append(card);root.naiLoadThumbnail(item.media_id,img);
        box.onchange=()=>{if(box.checked)selectedIndividuals.add(item.media_id);else selectedIndividuals.delete(item.media_id);create.disabled=!selectedIndividuals.size;};
        img.style.cursor='zoom-in';img.onclick=()=>{if(!img.currentSrc)return;const zoom=make('div','naiMatchZoom'),large=make('img');large.src=img.src;zoom.append(large);dialog.append(zoom);zoom.onclick=()=>zoom.remove();originalBlob(item.media_id).then(blob=>{if(zoom.isConnected){const url=URL.createObjectURL(blob);large.onload=large.onerror=()=>URL.revokeObjectURL(url);large.src=url;}}).catch(()=>{});};
      }
      individualShown=Math.min(individualResults.length,individualShown+5);individualMore.hidden=individualShown>=individualResults.length;individualMore.textContent='Show more individual images ('+individualShown+' / '+individualResults.length+')';
    }
    individualMore.onclick=paintIndividuals;
    function showIndividuals(job){
      individualResults=job.individual_results||[];individualShown=0;selectedIndividuals.clear();individualGrid.replaceChildren();querySets=job.query_sets||[];targetSet.replaceChildren();
      for(const set of querySets){const option=make('option','',set.name);option.value=set.set_id;targetSet.append(option);}
      targetSet.hidden=!querySets.length;setName.hidden=!!querySets.length;create.disabled=true;create.textContent=querySets.length?'Add selected images to this Set':'Create Set with selected images';
      createNote.textContent=querySets.length?'Adds only the selected ungrouped images to the chosen Set.':query.url?'Creates a Set with the selected library images. Your upload stays in the queue until you click Assign selected files.':'Creates a Set containing the current image and the selected library images. Existing main placement is preserved; assigned Purgatory images leave Purgatory.';
      const regularNote=createNote.textContent;
      const updateDestination=()=>{
        if(destination.value==='under_review'){
          create.textContent='Confirm under review';
          createNote.textContent='The selected photos will be saved in Sets under review.';
        }else{
          create.textContent=querySets.length?'Add selected images to this Set':'Create Set with selected images';
          createNote.textContent=regularNote;
        }
      };
      destination.onchange=updateDestination;updateDestination();
      individualSection.hidden=false;paintIndividuals();if(!individualResults.length)individualGrid.append(make('p','naiMatchNote','No other ungrouped images are available for this character.'));
    }
    create.onclick=async()=>{
      if(busy||!selectedIndividuals.size)return;if(!querySets.length&&!setName.value.trim()){setName.focus();status.textContent='Enter a name for the new Set.';return;}
      busy=true;const controls=[...wrap.querySelectorAll('button,input,select')];controls.forEach(el=>el.disabled=true);
      try{
        const body={job_id:jobId,media_ids:[...selectedIndividuals],name:setName.value.trim()};if(!query.url||query.video_frame_id)body.query_media_id=query.id;if(querySets.length)body.target_set_id=targetSet.value;
        const held=destination.value==='under_review';
        const saved=await request(held?'/api/review-sets/matching-create':'/api/sets/matching-create',body);
        await root.naiOutfitRefreshLibrary();await onChoose(saved.id,query,{held,group:saved});finish();
      }catch(e){status.textContent=e.message;}finally{busy=false;controls.forEach(el=>el.disabled=false);}
    };
    resetCrop.onclick=()=>{cropData=null;resetCrop.hidden=true;preview();run.click();};
    crop.onclick=async()=>{
      if(busy||!ready)return;busy=true;crop.disabled=true;run.disabled=true;select.disabled=true;resetCrop.disabled=true;
      try{
        const source=query.url?.startsWith('blob:')?await (await fetch(query.url)).blob():await originalBlob(query.id);
        const bitmap=await createImageBitmap(source);
        if(closed){bitmap.close();return;}
        const layer=make('div','naiMatchCrop');cropLayer=layer;
        const canvas=make('canvas'),scale=Math.min(1,1200/Math.max(bitmap.width,bitmap.height));canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);
        const sourceCanvas=make('canvas');sourceCanvas.width=canvas.width;sourceCanvas.height=canvas.height;sourceCanvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
        const ctx=canvas.getContext('2d');let start=null,rect=null;
        const paint=()=>{ctx.drawImage(sourceCanvas,0,0);if(rect){ctx.fillStyle='#0008';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(sourceCanvas,...rect,...rect);ctx.strokeStyle='#b5a1ff';ctx.lineWidth=3;ctx.strokeRect(...rect);}};
        const point=e=>{const b=canvas.getBoundingClientRect();return [Math.max(0,Math.min(canvas.width,(e.clientX-b.left)*canvas.width/b.width)),Math.max(0,Math.min(canvas.height,(e.clientY-b.top)*canvas.height/b.height))];};
        canvas.onpointerdown=e=>{start=point(e);canvas.setPointerCapture(e.pointerId);};
        canvas.onpointermove=e=>{if(!start)return;const end=point(e);rect=[Math.min(start[0],end[0]),Math.min(start[1],end[1]),Math.abs(end[0]-start[0]),Math.abs(end[1]-start[1])];apply.disabled=rect[2]<12||rect[3]<12;paint();};
        canvas.onpointerup=canvas.onpointercancel=()=>{start=null;};
        const controls=make('div','naiMatchCropTools'),apply=make('button','','Search this area'),cancel=make('button','','Cancel');apply.disabled=true;controls.append(apply,cancel);
        const dismiss=()=>{layer.remove();cropLayer=null;crop.focus();};cancel.onclick=dismiss;
        apply.onclick=()=>{if(!rect||apply.disabled)return;const out=make('canvas');out.width=Math.round(rect[2]);out.height=Math.round(rect[3]);out.getContext('2d').drawImage(sourceCanvas,...rect,0,0,out.width,out.height);cropData=out.toDataURL('image/jpeg',.94);queryPreview.src=cropData;resetCrop.hidden=false;dismiss();run.click();};
        layer.append(make('strong','',mode.value==='photoshoot'?'Drag a box around distinctive details':'Drag a box around the complete outfit'),make('span','naiMatchNote',mode.value==='photoshoot'?'Keep useful setting details in the box. This only changes the search; your image stays untouched.':'Include the clothing details. This only changes the search; your image stays untouched.'),canvas,controls);dialog.append(layer);paint();cancel.focus();
      }catch(e){status.textContent=e.message;}finally{busy=false;crop.disabled=false;run.disabled=false;select.disabled=false;resetCrop.disabled=false;}
    };
    run.onclick=async()=>{
      if(busy||discarding||!ready)return;busy=true;jobId=null;mode.disabled=true;run.disabled=true;select.disabled=true;crop.disabled=true;resetCrop.disabled=true;grid.replaceChildren();individualSection.hidden=true;more.hidden=true;progress.hidden=false;progress.removeAttribute('value');status.setAttribute('role','status');status.style.color='';status.textContent='Preparing search…';
      try{
        const health=await request('/api/health');if(!health.outfit_library_scan)throw Error('Restart the companion to install outfit matching, then retry.');
        const body={character_id:query.character_id,matching_mode:mode.value};if(cropData){body.image_base64=cropData.split(',')[1];if(!query.url)body.source_media_id=query.id;}else if(query.url)body.image_base64=await draftImage(query.url);else body.media_id=query.id;
        if(query.video_frame_id){body.video_frame_id=query.video_frame_id;delete body.media_id;if(!cropData)delete body.image_base64;}
        const extra=examples.filter(q=>q.id!==query.id);body.example_media_ids=[];body.example_images=[];
        for(const example of extra){if(example.url)body.example_images.push(await draftImage(example.url));else body.example_media_ids.push(example.id);}
        if(closed||discarding)return;
        let job=await request('/api/sets/find-matches',body);jobId=job.id;
        if(closed||discarding){await request('/api/sets/match-cancel',{id:jobId}).catch(()=>{});return;}
        while(!closed&&!discarding){
          status.textContent=job.phase+(job.running&&job.total?' · '+job.done.toLocaleString()+' / '+job.total.toLocaleString():'');
          if(job.cached_images!==undefined)status.textContent+=' · '+job.cached_images+' cached, '+job.new_images+' newly indexed';
          if(!job.running&&job.elapsed_seconds!==undefined)status.textContent+=' · '+job.elapsed_seconds.toFixed(1)+'s';
          if(job.total){progress.max=job.total;progress.value=job.done;}else progress.removeAttribute('value');
          if(!job.running){if(job.error)throw Error(job.error);results=job.results||[];shown=0;paintMore();if(!extra.length)showIndividuals(job);
            if(job.issues?.length||job.unsearchable_sets){status.setAttribute('role','alert');status.style.color='#ffbe80';status.textContent+='\nSome images could not be checked. Results are incomplete: '+(job.issues?.length||0)+' unavailable images; '+(job.unsearchable_sets||0)+' Sets without searchable images.';}
            if(!results.length)grid.append(make('p','naiMatchNote','No existing Set images are available to compare. Check individual images below.'));
            break;
          }
          await new Promise(r=>setTimeout(r,800));if(!closed)job=await request('/api/sets/match-status?id='+encodeURIComponent(job.id));
        }
      }catch(e){if(!closed&&!discarding)status.textContent=e.message;}finally{busy=false;if(!closed&&!discarding){mode.disabled=false;run.disabled=false;select.disabled=false;crop.disabled=false;resetCrop.disabled=false;progress.hidden=true;}}
    };
    preview();close.focus({preventScroll:true});await loadMode();if(!closed&&ready)run.click();
  };
})();
