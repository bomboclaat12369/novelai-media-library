using System;
using System.IO;
using System.Text.Json;

namespace NovelAI.MediaSuite;

internal static class WebsiteSetup
{
    internal static object Prepare(WritingStore store, string folder,Uri address,string url)
    {
        const string prefix="https://novelai.net/stories?id=";
        if(url==null || !url.StartsWith(prefix,StringComparison.Ordinal) ||
           !Guid.TryParseExact(url[prefix.Length..],"D",out var story))
            throw new ArgumentException("Paste the direct link to the dedicated duplicate, ending in ?id= followed by its story ID.");
        string site=prefix+story, origin=address.GetLeftPart(UriPartial.Authority);
        string Resource(string file)
        {
            using var stream=typeof(WebsiteSetup).Assembly.GetManifestResourceStream("website/"+file);
            using var reader=new StreamReader(stream);
            return reader.ReadToEnd();
        }
        return store.Change("website-linked",s=>{
            if(s.Jobs.Exists(j=>j.Phase=="generating"))throw new WritingConflict("Wait for the current request.");
            string key=s.WebsiteStory==site && s.WebsiteLink!=null?s.WebsiteLink:Guid.NewGuid().ToString("N");
            string tag=key[..8];
            string root=Path.Combine(folder,"writing","Edge Link");
            Directory.CreateDirectory(root);
            void Save(string name,string value)
            {
                string path=Path.Combine(root,name);
                File.WriteAllText(path+".new",value,WritingStore.Utf8);
                File.Move(path+".new",path,true);
            }
            foreach(var file in new[]{"worker.js","desk.js","site.js"})Save(file,Resource(file));
            Save("pair.js","const pair="+JsonSerializer.Serialize(new {key,origin,site,tag})+";");
            Save("manifest.json",JsonSerializer.Serialize(new {
                manifest_version=3,name="Media Suite · Writing Link",version="1.0.0",
                permissions=new[]{"storage"},
                background=new {service_worker="worker.js"},
                content_scripts=new[]{
                    new {matches=new[]{"http://127.0.0.1/*"},include_globs=new[]{origin+"/"},js=new[]{"pair.js","desk.js"},run_at="document_idle"},
                    new {matches=new[]{"https://novelai.net/stories*"},include_globs=new[]{site},js=new[]{"pair.js","site.js"},run_at="document_start"}
                }
            }));
            var script=Resource("working-copy.ts").Replace("STORY_ID",story.ToString()).Replace("LINK_TAG",tag);
            s.WebsiteStory=site;s.WebsiteLink=key;s.WebsiteEnabled=true;s.ContextVersion++;
            return new {folder=root,script,tag};
        });
    }
}
