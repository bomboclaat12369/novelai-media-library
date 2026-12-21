// Local, on-demand photo chronology. Keep dates separate from import order and manual Old.
(()=>{
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root?.naiGetLibrary)return;
  const byId=id=>root.getElementById(id);
  const style=document.createElement('style');
  style.textContent=String.raw`
    #naiPhotoDates{display:flex;align-items:center;flex-wrap:wrap;gap:5px 10px;padding:7px 10px;
      background:var(--surface,#242220);font-size:12px;color:#ece5d9;border-bottom:1px solid #51483b}
    #naiPhotoDates[hidden],#naiPhotoDates [hidden]{display:none!important}
    #naiPhotoDates button{font-size:11px;padding:3px 8px}
    #naiPhotoDates progress{width:64px;height:6px;accent-color:#efbe67}
    #naiPhotoDates label{display:flex;align-items:center;gap:5px;cursor:pointer}
    #naiPhotoDates input{width:auto;accent-color:#efbe67}
    #grid .naiPhotoDay{position:absolute;left:5px;bottom:5px;max-width:calc(100% - 10px);box-sizing:border-box;
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:3px 3px;border-radius:4px;z-index:5;
      font:600 10px/1.2 system-ui;font-variant-numeric:tabular-nums;background:#100f0fdf;color:#fff}
    #grid .naiPhotoDay.estimated{color:#ffda96}
    #grid .naiPhotoDay.unknown{color:#c3c0ba}
    #grid .naiSetTile .naiPhotoDay,#grid.tagOld .tile .naiPhotoDay{bottom:36px}
  `;
  root.append(style);
  const bar=document.createElement('div');bar.id='naiPhotoDates';bar.hidden=true;
  bar.innerHTML='<progress aria-label="Reading photo dates"></progress><span role="status"></span>'+
    '<label><input type="checkbox"> Include Set-only photos</label>'+
    '<button type="button">Refresh dates</button>';
  byId('grid').before(bar);
  const message=bar.querySelector('span'),progress=bar.querySelector('progress'),button=bar.querySelector('button');
  const include=bar.querySelector('input');
  let ticket=0,key='',result=null,loading=false,failed=false,timer,scope='',active=false;
  const token=/(?:^|\s)(date|before|after|from|to):([^\s]+)/gi;
  const hasDate=q=>/(?:^|\s)(date|before|after|from|to):\S+/i.test(q);
  const stamp=id=>result?.photos[id];
  const refresh=()=>root.naiReapplyCombinedFilters();
  include.onchange=refresh;
  button.onclick=()=>{key=key.split('|')[0]+'|refresh';refresh()};
  function begin(owner,lib){
    const next=owner+'|'+lib.revision;
    if(next===key)return;
    if(!key.startsWith(owner+'|'))include.checked=false;
    key=next;result=null;failed=false;loading=true;
    const current=++ticket,start=Date.now();
    clearInterval(timer);
    const update=()=>{message.textContent='Reading photo dates · '+Math.floor((Date.now()-start)/1000)+'s'};
    update();timer=setInterval(update,1000);
    fetch('/api/photo-dates?character_id='+encodeURIComponent(owner),{cache:'no-store'}).then(async response=>{
      if(!response.ok)throw Error();
      const data=await response.json();
      if(data.owner!==owner||data.revision!==lib.revision||data.version!==1||!data.photos)throw Error();
      if(current===ticket)result=data;
    }).catch(()=>{if(current===ticket)failed=true}).finally(()=>{
      if(current!==ticket)return;
      loading=false;clearInterval(timer);
      if(active)refresh();
    });
  }
  root.naiDateView=(mode,q,lib,context)=>{
    const owner=byId('characterSelect').value;
    const enabled=(mode?.startsWith('photo_date')||hasDate(q))&&lib?.characters.some(c=>c.id===owner);
    scope=context;
    bar.hidden=!(active=!!enabled);
    if(!active){include.checked=false;return}
    begin(owner,lib);
    include.parentElement.hidden=context!=='main';
    if(context!=='main')include.checked=false;
    button.disabled=loading;progress.hidden=!loading;
    if(!loading){
      if(failed)message.textContent='Dates unavailable. Refresh the Library and check the companion update.';
      else{
        const rows=Object.values(result.photos),estimated=rows.filter(r=>r.estimate).length;
        message.textContent=(context==='sets'?'Earliest photo · ':'')+
          (rows.length-estimated).toLocaleString()+' dated · '+estimated.toLocaleString()+' estimated (~) · '+
          (result.total-rows.length).toLocaleString()+' unknown across character'+
          (result.partial?' · Workbench unavailable':'');
      }
    }
  };
  root.naiDateKey=()=>active?key+'|'+!!result+'|'+scope:'';
  root.naiDateAll=()=>active&&scope==='main'&&include.checked;
  root.naiDateActive=()=>active;
  root.naiDateSearch=q=>{
    if(!hasDate(q))return null;
    const tests=[];
    const rest=q.replace(token,(_,word,value)=>{
      const op=word.toLowerCase(),part=value.toLowerCase();
      if(op==='date'&&['unknown','known','estimated','post'].includes(part)){
        tests.push(r=>part==='unknown'?!r:part==='known'?!!r:part==='estimated'?!!r?.estimate:!!r&&!r.estimate);
      }else if(/^\d{4}(?:-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?)?$/.test(part)){
        tests.push(r=>{
          if(!r)return false;
          const v=r.day.slice(0,part.length);
          return op==='before'?v<part:op==='after'?v>part:op==='from'?v>=part:op==='to'?v<=part:v===part;
        });
      }else tests.push(()=>false);
      return ' ';
    }).trim();
    return {rest,match:m=>!!result&&m?.media_type==='image'&&tests.every(test=>test(stamp(m.id)))};
  };
  function earliest(set){
    let first;
    for(const mid of set.media_ids||[]){
      const r=stamp(mid);
      if(r&&(!first||r.day<first.day||(r.day===first.day&&!r.estimate)))first=r;
    }
    return first;
  }
  root.naiChronological=(items,direction,isSet=false)=>{
    if(!active||!result)return items;
    const dates=new Map(items.map(m=>[m.id,isSet?earliest(m):stamp(m.id)]));
    return [...items].sort((a,b)=>{
      const x=dates.get(a.id),y=dates.get(b.id);
      if(!x||!y)return Number(!!y)-Number(!!x);
      return direction*x.day.localeCompare(y.day)||Number(x.estimate)-Number(y.estimate);
    });
  };
  root.naiPaintDate=(tile,item,isSet=false)=>{
    if(!active||!result)return;
    const row=isSet?earliest(item):stamp(item.id);
    if(!isSet&&item.media_type!=='image')return;
    const tag=document.createElement('span');
    tag.className='naiPhotoDay'+(!row?' unknown':row.estimate?' estimated':'');
    tag.textContent=row?(row.estimate?'~ ':'')+row.day:'Undated';
    tag.title=row?[(isSet?'Earliest dated photo · ':'')+row.source,row.estimate?'Estimate':'Recorded post',
        row.copy?'Confirmed copy':'',row.post&&row.post!==row.day?'First post '+row.post:''].filter(Boolean).join(' · '):'No usable source date';
    tile.append(tag);
  };
})();
