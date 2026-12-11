'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const html=fs.readFileSync(path.join(__dirname,'../webui/workbench.html'));
const rows=[{appid:'620',name:'Portal fixture',installed:true,mode:'fixed',lua:true,manifests:2,buildid:'777',mtime:100}];
let lua='addappid(620)\nsetManifestid(123, "123")',active='old',blocked=false;
const tasks=new Map(),hits=[];let serial=0;
function job(done){const id=(++serial).toString(16).padStart(12,'0');tasks.set(id,done);return {job:id};}
const server=http.createServer(async(req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1'),p=url.pathname;let out,status=200;
  let body={};if(req.method==='POST'){let raw='';for await(const chunk of req)raw+=chunk;try{body=JSON.parse(raw||'{}');}catch{res.writeHead(400).end();return;}}
  hits.push([req.method,p]);
  if(p==='/'){res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html);return;}
  switch(p){
    case '/api/list':out=rows;break;
    case '/api/health':out={steam_ok:true,steam_running:false,steam_dir:'D:\\fixture',kernel:{ready:true,cfg:blocked},key:{has_key:true,valid:true},client:{current_built:active,target:{version:'1779486452'}}};break;
    case '/api/search':out={results:url.searchParams.get('q')==='105600'?[{appid:'105600',name:'Terraria fixture'}]:[]};break;
    case '/api/unlock':out=job(()=>{if(!rows.some(r=>r.appid===body.target))rows.push({appid:body.target,name:'Terraria fixture',lua:true,mode:'fixed',mtime:110});});break;
    case '/api/job':{const f=tasks.get(url.searchParams.get('id'));if(!f){status=404;out={error:'unknown job'};}else{f();tasks.set(url.searchParams.get('id'),()=>{});out={state:'done',log:['fixture finished']};}break;}
    case '/api/lua-read':out={text:lua,mode:rows[0].mode};break;
    case '/api/lua-write':if(lua!==body.expected){status=400;out={error:'stale test'};}else{lua=body.text;rows[0].mode=lua.includes('-- setManifestid')?'auto':'fixed';out={ok:true,message:'fixture write'};}break;
    case '/api/client-downgrade':out=job(()=>{active='2026-05-22 fixture';blocked=true;});break;
    case '/test/state':out={hits,active,blocked,lua};break;
    default:status=404;out={error:'unsupported fixture route'};
  }
  res.writeHead(status,{'Content-Type':'application/json; charset=utf-8'}).end(JSON.stringify(out));
});
server.listen(0,'127.0.0.1',()=>console.log(server.address().port));
