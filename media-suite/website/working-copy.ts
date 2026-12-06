// Install only on the dedicated, replaceable NovelAI working copy.
const api1=api.v1, tag='Suite LINK_TAG ', allowed=async()=>await api1.story.id()==='STORY_ID'
const read=async()=> (await api1.document.scan()).map(({section:s})=>({text:s.text,source:s.source||'story'}))
const encode=rows=>JSON.stringify(rows,['text','source'])
const flat=rows=>rows.map(s=>s.text).join('\n')
function digest(t) {
    let h=2166136261,v=5381
    for(let i=0;i<t.length;i++){h=Math.imul(h^t.charCodeAt(i),16777619);v=Math.imul(v,33)^t.charCodeAt(i)}
    return [t.length,h>>>0,v>>>0].map(n=>n.toString(36)).join('-')
}
let staged=null, task=null, serial=0, last=null
const button={type:'toolbarButton',id:'suiteCopy',text:tag+'Ready',callback:show}
async function mark(status){await api1.ui.update([{...button,text:tag+status}])}
// Keep unchanged paragraphs, including their formatting and origin. A single
// giant removal can block the website for minutes before it returns control.
async function replaceRows(before,rows) {
    const doc=api1.document, ids=await doc.sectionIds()
    if(ids.length!==before.length)throw Error()
    const same=(a,b)=>a.text===b.text && a.source===b.source
    let left=0, tail=0
    const shared=Math.min(before.length,rows.length)
    while(left<shared && same(before[left],rows[left]))left++
    while(tail<shared-left && same(before[before.length-1-tail],rows[rows.length-1-tail]))tail++
    const end=rows.length-tail, oldEnd=before.length-tail
    if(left===end && left===oldEnd)return
    const common=Math.min(end,oldEnd), batch=48
    const checkpoint=async remaining=>{
        if(!await allowed())throw Error()
        await mark('Staging '+remaining)
    }
    // Each bounded transaction releases the website event loop. The document
    // stays locked until a complete final scan succeeds or staging stops.
    for(let at=oldEnd;at>common;at-=batch) {
        const start=Math.max(common,at-batch)
        await checkpoint(at-common+end-left)
        await doc.transaction(async()=>doc.removeParagraphs(ids.slice(start,at).reverse()))
    }
    for(let at=left;at<common;at+=batch) {
        const edits=[]
        for(let i=at;i<Math.min(common,at+batch);i++)if(!same(before[i],rows[i]))
            edits.push({sectionId:ids[i],section:{...rows[i],origin:[],formatting:[]}})
        if(!edits.length)continue
        await checkpoint(end-at)
        await doc.transaction(async()=>doc.updateParagraphs(edits))
    }
    // Insert from the end so the anchor stays the same even across batches.
    for(let at=end;at>common;at-=batch) {
        await checkpoint(at-common)
        const chunk=rows.slice(Math.max(common,at-batch),at)
        await doc.transaction(async()=>doc.insertParagraphsAfter(common?ids[common-1]:0,chunk))
    }
}
async function show() {
    if(!await allowed() || task)return
    if(!await api1.permissions.has('documentEdit')) {
        if(!await api1.permissions.request('documentEdit','Replace only the text in this dedicated working copy when you send from Media Suite.'))return
        await mark('Ready')
        return
    }
    const prior=encode(await read())
    let request=''
    const modal=await api1.ui.modal.open({type:'modal',title:tag+'Working copy',content:[
        {type:'text',text:'Writing Link 1.1 · The Suite verifies and backs up this copy before replacing its text.'},
        {type:'multilineTextInput',initialValue:prior,onChange:v=>{request=v}},
        {type:'button',text:'Stage passage',callback:async()=>{
            let blocked=false
            try {
                const msg=JSON.parse(request)
                if(!await allowed() || msg.expected!==digest(prior) || !Array.isArray(msg.rows) || !msg.rows.length ||
                   msg.rows.some(s=>typeof s.text!=='string' || !['story','instruction'].includes(s.source)))throw Error()
                await api1.editor.block(true)
                blocked=true
                if(!await allowed() || encode(await read())!==prior)throw Error()
                const rows=msg.rows.map(s=>({text:s.text,source:s.source}))
                await replaceRows(JSON.parse(prior),rows)
                if(!await allowed() || encode(await read())!==encode(rows))throw Error()
                staged={rows,id:msg.id}
                await mark('Staged '+digest(encode(rows)))
            } catch {staged=null;await mark('Changed')}
            finally {if(blocked)await api1.editor.block(false);await modal.close()}
        }}
    ]})
}
api1.hooks.register('onContextBuilt',async p=>{
    if(p.dryRun || !await allowed() || !staged)return
    const rows=await read()
    if(encode(rows)!==encode(staged.rows) && (!last || encode(rows)!==last.after)) {
        staged=null;await mark('Changed');return {stopGeneration:true}
    }
    task={before:flat(staged.rows),chunks:0,final:false,id:p.continuityId}
})
api1.hooks.register('onResponse',p=>{
    if(task && task.id===p.continuityId){task.chunks++;if(p.final)task.final=true}
})
api1.hooks.register('onGenerationEnd',async p=>{
    if(!task || task.id!==p.continuityId || !await allowed())return
    const current=task, rows=await read(), text=flat(rows)
    task=null
    if(!current.final || !current.chunks || !text.startsWith(current.before) || text.length===current.before.length) {
        staged=null;last=null;await mark('Incomplete');return
    }
    const delta=text.slice(current.before.length)
    last={after:encode(rows)}
    await mark('Done '+(++serial)+' '+String(p.model).replace(/[^\w.-]/g,'_')+' '+current.chunks+' '+digest(delta))
})
if(await allowed())await api1.ui.register([{...button,text:tag+(await api1.permissions.has('documentEdit')?'Ready':'Allow')}])
