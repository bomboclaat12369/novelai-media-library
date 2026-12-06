// Install only on the dedicated, replaceable NovelAI working copy.
const api1=api.v1, tag='Suite LINK_TAG ', allowed=async()=>await api1.story.id()==='STORY_ID'
const read=async()=> (await api1.document.scan()).map(({section:s})=>({text:s.text,source:s.source||'story'}))
const flat=rows=>rows.map(s=>s.text).join('\n')
function digest(t) {
    let h=2166136261,v=5381
    for(let i=0;i<t.length;i++){h=Math.imul(h^t.charCodeAt(i),16777619);v=Math.imul(v,33)^t.charCodeAt(i)}
    return [t.length,h>>>0,v>>>0].map(n=>n.toString(36)).join('-')
}
let staged=null, task=null, serial=0, last=null
const button={type:'toolbarButton',id:'suiteCopy',text:tag+'Ready',callback:show}
async function mark(status){await api1.ui.update([{...button,text:tag+status}])}
async function show() {
    if(!await allowed() || task)return
    if(!await api1.permissions.has('documentEdit')) {
        if(!await api1.permissions.request('documentEdit','Replace only the text in this dedicated working copy when you send from Media Suite.'))return
        await mark('Ready')
        return
    }
    const prior=JSON.stringify(await read())
    let request=''
    const modal=await api1.ui.modal.open({type:'modal',title:tag+'Working copy',content:[
        {type:'text',text:'The Suite verifies and backs up this copy before replacing its text.'},
        {type:'multilineTextInput',initialValue:prior,onChange:v=>{request=v}},
        {type:'button',text:'Stage passage',callback:async()=>{
            let blocked=false
            try {
                const msg=JSON.parse(request)
                if(!await allowed() || msg.expected!==digest(prior) || !Array.isArray(msg.rows) || !msg.rows.length ||
                   msg.rows.some(s=>typeof s.text!=='string' || !['story','instruction'].includes(s.source)))throw Error()
                await api1.editor.block(true)
                blocked=true
                if(!await allowed() || JSON.stringify(await read())!==prior)throw Error()
                const rows=msg.rows.map(s=>({text:s.text,source:s.source}))
                const ids=await api1.document.sectionIds()
                if(JSON.stringify(rows)!==prior)await api1.document.transaction(async()=>{
                    if(ids.length>1)await api1.document.removeParagraphs(ids.slice(1))
                    if(ids.length) {
                        await api1.document.updateParagraph(ids[0],{...rows[0],origin:[],formatting:[]})
                        if(rows.length>1)await api1.document.insertParagraphsAfter(ids[0],rows.slice(1))
                    } else await api1.document.appendParagraphs(rows)
                })
                if(!await allowed() || JSON.stringify(await read())!==JSON.stringify(rows))throw Error()
                staged={rows,id:msg.id}
                await mark('Staged '+digest(JSON.stringify(rows)))
            } catch {staged=null;await mark('Changed')}
            finally {if(blocked)await api1.editor.block(false);await modal.close()}
        }}
    ]})
}
api1.hooks.register('onContextBuilt',async p=>{
    if(p.dryRun || !await allowed() || !staged)return
    const rows=await read()
    if(JSON.stringify(rows)!==JSON.stringify(staged.rows) && (!last || JSON.stringify(rows)!==last.after)) {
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
    last={after:JSON.stringify(rows)}
    await mark('Done '+(++serial)+' '+String(p.model).replace(/[^\w.-]/g,'_')+' '+current.chunks+' '+digest(delta))
})
if(await allowed())await api1.ui.register([{...button,text:tag+(await api1.permissions.has('documentEdit')?'Ready':'Allow')}])
