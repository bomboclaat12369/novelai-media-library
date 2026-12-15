// Zoom the decoded original only. Keep the saved crop's inline transform and clip intact.
(() => {
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root)return;
  const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
  const style=document.createElement('style');
  style.textContent=`
    #stages .stage img[data-zoom-percent],#lightRoot .lightbox img[data-zoom-percent] {
      position:absolute!important;max-width:none!important;max-height:none!important;
      left:var(--photo-left)!important;top:var(--photo-top)!important;
      width:var(--photo-width)!important;height:var(--photo-height)!important;
      cursor:grab!important;user-select:none;-webkit-user-drag:none
    }
    #stages .stage img[data-zoom-percent]:active,#lightRoot .lightbox img[data-zoom-percent]:active{cursor:grabbing!important}
    #lightRoot .lightbox {overflow:hidden}
    #lightRoot .lightbox > button {z-index:3}
    .photoZoomReadout {position:absolute;bottom:12px;left:50%;transform:translateX(-50%);pointer-events:none;
      padding:4px 9px;border-radius:6px;background:#12100fe6;color:#f4e4c8;font:600 12px system-ui;z-index:2}
  `;
  root.append(style);

  function bind(pane,button) {
    const full=pane.classList.contains('lightbox');
    const original=()=>pane.querySelector(full?':scope > img':':scope > img[data-media-id]');
    let view=null,drag=null,pending=null,timer;
    const info=document.createElement('span');
    info.className='photoZoomReadout';
    function reset(){
      if(view){
        const img=view.img;
        for(const prop of ['width','height','left','top']){
          // The crop editor writes its own geometry on resize. Only restore what we still own.
          const name='--photo-'+prop;
          if(img.style.getPropertyValue(prop)==='var('+name+')')
            img.style.setProperty(prop,view.original[prop],'important');
          img.style.removeProperty(name);
        }
        delete img.dataset.zoomPercent;
      }
      view=drag=pending=null;
      info.remove();
      clearTimeout(timer);
      button?.setAttribute('aria-pressed','false');
    }
    function measure(img){
      const r=img.getBoundingClientRect(),p=pane.getBoundingClientRect();
      if(!r.width||!r.height||!img.naturalWidth||!img.naturalHeight)return null;
      const w=img.naturalWidth,h=img.naturalHeight;
      // Saved top/bottom trims use the crop editor's rounded pixel boundaries.
      const [,top,bottom]=(img.dataset.naiCropKey||'').split(':');
      const start=Math.round(h*(Number(top)||0)),end=Math.round(h*(1-(Number(bottom)||0)));
      const fit=Math.min(r.width/w,r.height/h);
      const width=w*fit,height=(end-start)*fit;
      const left=r.left+(r.width-width)/2,upper=r.top+(r.height-h*fit)/2+start*fit;
      const original={};
      if(img.dataset.naiCropKey){
        for(const prop of ['width','height','left','top']){
          original[prop]=img.style.getPropertyValue(prop);
          img.style.setProperty(prop,'var(--photo-'+prop+')','important');
        }
      }
      return {img,original,start,src:img.src,crop:img.dataset.naiCropKey,fit,width,height,left,upper,x:left,y:upper,factor:1,
        px:p.left+pane.clientLeft,py:p.top+pane.clientTop,
        pw:pane.clientWidth,ph:pane.clientHeight};
    }
    function draw(v,x,y){
      const f=v.factor,dpr=window.devicePixelRatio||1;
      function limit(value,edge,available,size){
        if(size<=available)return edge+(available-size)/2;
        return clamp(Math.round(value*dpr)/dpr,edge+available-size,edge);
      }
      v.x=limit(x,v.px,v.pw,v.width*f);
      v.y=limit(y,v.py,v.ph,v.height*f);
      // Size the original directly. At 100% every source pixel lands on one device pixel.
      const scale=v.fit*f;
      const style=v.img.style;
      style.setProperty('--photo-width',v.img.naturalWidth*scale+'px');
      style.setProperty('--photo-height',v.img.naturalHeight*scale+'px');
      style.setProperty('--photo-left',(v.x-v.px)+'px');
      style.setProperty('--photo-top',(v.y-v.py-v.start*scale)+'px');
      v.img.dataset.zoomPercent=String(Math.round(v.fit*f*dpr*100));
    }
    function zoom(delta,x,y){
      const img=original();
      if(!img?.complete||!img.naturalWidth){
        // During a slow load the temporary thumbnail must stay at fit.
        if(!full && pane.querySelector(':scope > img') && delta>0)
          pending={delta,x,y,token:pane._naiRenderToken};
        else pending=null;
        return;
      }
      if(view?.img!==img) reset();
      if(!view && delta<=0)return;
      const v=view || measure(img);
      if(!v)return;
      view=v;
      const native=1/(v.fit*(window.devicePixelRatio||1)),old=v.factor;
      let next=clamp(old*Math.exp(delta),1,Math.max(8,native*2));
      if(native>1.001 && (old-native)*(next-native)<0)next=native;
      if(next<=1.0001){reset();return}
      v.factor=next;
      draw(v,x-(x-v.x)*next/old,y-(y-v.y)*next/old);
      button?.setAttribute('aria-pressed','true');
      info.textContent=img.dataset.zoomPercent+'%';
      if(!info.isConnected)pane.append(info);
      clearTimeout(timer);
      timer=setTimeout(()=>info.remove(),950);
    }
    function ready(){
      const img=original();
      if(view && view.img!==img)reset();
      if(!pending || !img?.complete || !img.naturalWidth)return;
      const request=pending;pending=null;
      if(request.token===pane._naiRenderToken)zoom(request.delta,request.x,request.y);
    }
    const observer=new MutationObserver(()=>{
      if(view && (view.img.src!==view.src || view.img.dataset.naiCropKey!==view.crop))reset();
      ready();
    });
    observer.observe(pane,{childList:true,subtree:true,attributes:true,attributeFilter:['src','data-nai-crop-key']});
    pane.addEventListener('load',ready,true);
    let size=[pane.clientWidth,pane.clientHeight];
    const resize=new ResizeObserver(()=>{
      if(size[0]!==pane.clientWidth||size[1]!==pane.clientHeight)reset();
      size=[pane.clientWidth,pane.clientHeight];
    });
    resize.observe(pane);
    pane.addEventListener('wheel',e=>{
      if(e.ctrlKey||e.metaKey||!e.deltaY||e.target.closest('button,video')||!pane.querySelector(':scope > img'))return;
      e.preventDefault();
      e.stopPropagation();
      const delta=e.deltaY*(e.deltaMode===1?36:e.deltaMode===2?120:1);
      zoom(clamp(-delta/550,-.45,.45),e.clientX,e.clientY);
    },{passive:false});
    pane.addEventListener('pointerdown',e=>{
      if(!view||e.target!==view.img||e.button!==0)return;
      e.preventDefault();
      view.img.setPointerCapture(e.pointerId);
      drag={id:e.pointerId,dx:e.clientX-view.x,dy:e.clientY-view.y};
    });
    pane.addEventListener('pointermove',e=>{
      if(view && drag?.id===e.pointerId)draw(view,e.clientX-drag.dx,e.clientY-drag.dy);
    });
    pane.addEventListener('lostpointercapture',()=>{drag=null});
    pane.addEventListener('dblclick',e=>{if(view && e.target===view.img)reset()});
    reset();
    return {
      toggle(){
        if(view || pending){reset();return}
        const r=pane.getBoundingClientRect();
        zoom(Math.log(2),r.left+r.width/2,r.top+r.height/2);
      },
      dispose(){reset();observer.disconnect();resize.disconnect()}
    };
  }
  root.naiBindPhotoZoom=bind;
  const light=root.getElementById('lightRoot');
  if(light){
    let current;
    new MutationObserver(()=>{
      current?.dispose();
      const box=light.querySelector('.lightbox');
      current=box && bind(box);
    }).observe(light,{childList:true});
  }
})();
