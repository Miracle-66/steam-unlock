'use strict';
/* 单文件预览的真实 Lua / ZIP 读取与导出，仅操作内存中的示例配置。 */
(() => {
  const encoder = new TextEncoder(), decoder = new TextDecoder('utf-8', {fatal: true});
  const cap = 16 * 1024 * 1024;
  function crc32(data) { let c = -1; for (const byte of data) { c ^= byte; for (let n=0;n<8;n++) c = (c>>>1) ^ ((c&1) ? 0xedb88320 : 0); } return (c^-1)>>>0; }
  function zip(files) {
    const chunks = [], central = []; let offset = 0;
    for (const [name, data] of files) {
      const n = encoder.encode(name), d = typeof data === 'string' ? encoder.encode(data) : data, crc = crc32(d);
      const h = new Uint8Array(30+n.length), v = new DataView(h.buffer);
      v.setUint32(0,0x04034b50,true); v.setUint16(4,20,true); v.setUint16(6,0x800,true); v.setUint32(14,crc,true); v.setUint32(18,d.length,true); v.setUint32(22,d.length,true); v.setUint16(26,n.length,true); h.set(n,30);
      const ch = new Uint8Array(46+n.length), cv = new DataView(ch.buffer);
      cv.setUint32(0,0x02014b50,true); cv.setUint16(4,20,true); cv.setUint16(6,20,true); cv.setUint16(8,0x800,true); cv.setUint32(16,crc,true); cv.setUint32(20,d.length,true); cv.setUint32(24,d.length,true); cv.setUint16(28,n.length,true); cv.setUint32(42,offset,true); ch.set(n,46);
      chunks.push(h,d); central.push(ch); offset += h.length+d.length;
    }
    const size = central.reduce((n,c)=>n+c.length,0), end = new Uint8Array(22), ev = new DataView(end.buffer);
    ev.setUint32(0,0x06054b50,true); ev.setUint16(8,files.size,true); ev.setUint16(10,files.size,true); ev.setUint32(12,size,true); ev.setUint32(16,offset,true);
    const all = new Uint8Array(offset+size+22); let at=0; for (const c of [...chunks,...central,end]) { all.set(c,at); at+=c.length; } return all;
  }
  function encode(data) { let out=''; for(let i=0;i<data.length;i+=8192) out+=String.fromCharCode(...data.subarray(i,i+8192)); return btoa(out); }
  const parsedText = (text) => text.replace(/--\[\[[\s\S]*?\]\]/g,'').replace(/\b(addappid|setManifestid|addtoken)[ \t]+\(/g,'$1(').replace(/'([a-fA-F0-9]+)'/g,'"$1"');
  const references = (text) => [...parsedText(text).matchAll(/(?:setManifestid|addappid)\(\s*(\d+)\s*,\s*(?:\d+\s*,\s*)?"(\d{10,30})"/g)].map((m)=>m[1]+'_'+m[2]+'.manifest');
  function lua(appid, revision=1) { return 'addappid('+appid+')\naddappid('+(+appid+1)+', 1, "'+'a'.repeat(64)+'")\n--setManifestid('+(+appid+1)+', "123456789012'+revision+'")\n'; }
  let configs = new Map(), manifests = new Map(), plans = new Map(), backups = new Map(), seq=0;
  function reset(rows) {
    configs = new Map(rows.map((r)=>[r.appid,encoder.encode(lua(r.appid))])); manifests = new Map(); plans = new Map(); backups = new Map();
    rows.filter((r)=>r.manifests).forEach((r)=>references(lua(r.appid)).forEach((n)=>manifests.set(n,encoder.encode('DEMO MANIFEST: '+n))));
  }
  async function entries(bytes, filename) {
    if (bytes[0] !== 80 || bytes[1] !== 75) { if (!/\.lua$/i.test(filename)) throw new Error('请选择 Lua 或 ZIP'); return [[filename,bytes]]; }
    const v = new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength); let end=-1;
    for (let i=bytes.length-22;i>=Math.max(0,bytes.length-65557);i--) if(v.getUint32(i,true)===0x06054b50){end=i;break;}
    if(end<0)throw new Error('ZIP 文件不完整');
    const count=v.getUint16(end+10,true); if(count>1000)throw new Error('包内文件过多'); let at=v.getUint32(end+16,true), expanded=0; const out=[];
    for(let i=0;i<count;i++){
      if(v.getUint32(at,true)!==0x02014b50)throw new Error('ZIP 格式无效');
      const flags=v.getUint16(at+8,true), method=v.getUint16(at+10,true), size=v.getUint32(at+20,true), full=v.getUint32(at+24,true), nl=v.getUint16(at+28,true), extra=v.getUint16(at+30,true), comment=v.getUint16(at+32,true), pos=v.getUint32(at+42,true);
      const name=new TextDecoder().decode(bytes.subarray(at+46,at+46+nl)).replaceAll('\\','/');
      if(name.startsWith('/')||name.split('/').some((p)=>p==='..'||p.includes(':'))||((v.getUint32(at+38,true)>>>16)&0xf000)===0xa000)throw new Error('包内包含无效路径或符号链接');
      if(flags&1)throw new Error('请使用未加密的 ZIP'); expanded+=full; if(expanded>cap)throw new Error('解压后的配置包不能超过 16 MB');
      at+=46+nl+extra+comment; if(name.endsWith('/'))continue;
      if(!/\.lua$/i.test(name)&&!/(?:^|\/)\d{1,12}_\d{10,30}\.manifest$/i.test(name)){out.push([name,null]);continue;}
      if(v.getUint32(pos,true)!==0x04034b50)throw new Error('ZIP 文件不完整');
      const start=pos+30+v.getUint16(pos+26,true)+v.getUint16(pos+28,true); let data=bytes.subarray(start,start+size);
      if(data.length!==size)throw new Error('ZIP 文件不完整');
      if(method===8){
        const reader=new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader(); const parts=[];let total=0;
        try { for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>cap)throw new Error('解压内容过大');parts.push(value);} } finally { await reader.cancel(); }
        data=new Uint8Array(total);let p=0;for(const part of parts){data.set(part,p);p+=part.length;}
      } else if(method!==0)throw new Error('请使用普通 ZIP 或直接导入 Lua');
      if(data.length!==full||crc32(data)!==v.getUint32(pos+14,true))throw new Error('ZIP 内容校验失败'); out.push([name,data]);
    }
    return out;
  }
  async function preview(body, rows) {
    const bytes=Uint8Array.from(atob(body.data),(c)=>c.charCodeAt(0));if(bytes.length>8*1024*1024)throw new Error('文件不能超过 8 MB');
    const files=new Map(),games=[],needed=new Set();let ignored=0;
    for(const [path,data] of await entries(bytes,body.filename||'')){
      const name=path.split('/').pop();if(!data){ignored++;continue;}
      if(/\.lua$/i.test(name)){
        if(data.length>1024*1024)throw new Error('Lua 配置不能超过 1 MB');const text=parsedText(decoder.decode(data));
        const id=text.match(/^[ \t]*addappid\(\s*(\d{1,12})(?:\s*,|\s*\))/m)?.[1];if(!id)throw new Error('Lua 中找不到主游戏 addappid(App ID)');
        const named=name.match(/^(\d+)\.lua$/i)?.[1];if(named&&named!==id)throw new Error('Lua 文件名与主 App ID 不一致');
        if(body.appid&&String(body.appid)!==id)throw new Error('文件属于 App ID '+id+'，当前选择的是 '+body.appid+'；没有替换任何文件');
        const statement=/^(?:addappid\(\s*\d+\s*(?:,\s*\d+\s*(?:,\s*"(?:[a-fA-F0-9]{64}|\d{10,30})"\s*)?)?\)|setManifestid\(\s*\d+\s*,\s*"\d{10,30}"\s*\)|addtoken\(\s*\d+\s*,\s*"?\d+"?\s*\))\s*;?\s*(?:--.*)?$/;
        if(text.split(/\r?\n/).some((l)=>l.trim()&&!l.trim().startsWith('--')&&!statement.test(l.trim())))throw new Error('Lua 包含不支持的语句；仅接受游戏配置');
        if(files.has(id+'.lua')){if(encode(files.get(id+'.lua'))!==encode(data))throw new Error('有两份不同的游戏配置');ignored++;continue;}
        const refs=[...new Set(references(text))],old=configs.get(id),before=old?references(decoder.decode(old)):[];refs.forEach((n)=>needed.add(n));
        games.push({appid:id,conflict:configs.has(id),changed:!old||encode(old)!==encode(data),changed_refs:refs.filter((n)=>!before.includes(n)).length,source_file:name,needed:refs,depots:refs.length});files.set(id+'.lua',data);
      } else {if(!data.length)throw new Error('清单文件为空');const n=name.toLowerCase();if(files.has(n)&&encode(files.get(n))!==encode(data))throw new Error('有两份不同的清单');files.set(n,data);}
    }
    if(!games.length)throw new Error('没有找到游戏 Lua');
    for(const n of files.keys())if(n.endsWith('.manifest')&&!needed.has(n)){files.delete(n);ignored++;}
    const missing=[...needed].filter((n)=>!files.has(n)&&!manifests.has(n));
    games.forEach((g)=>{g.missing=g.needed.filter((n)=>missing.includes(n)).length;g.included=g.needed.filter((n)=>files.has(n)).length;g.cached=g.needed.filter((n)=>!files.has(n)&&manifests.has(n)).length;});
    const token='demo-plan-'+(++seq),result={token,games,files:files.size,bytes:bytes.length,conflicts:games.filter((g)=>g.conflict).length,missing,ignored};plans.set(token,{result,files});return result;
  }
  let customRepos = [];
  async function request(path,body,rows) {
    if(path==='/api/community/sources') {
      if(body) { if(body.repos.some((r)=>!/^\w[\w.-]*\/\w[\w.-]*$/.test(r)) || body.repos.length>5) throw new Error('请填写 owner/repo'); customRepos=body.repos; }
      return {ok:true,sources:[...['Auiowu/ManifestAutoUpdate','Satisl/MAU','SteamAutoCracks/ManifestHub'].map((repo)=>({repo,builtin:true})),...customRepos.map((repo)=>({repo,builtin:false}))]};
    }
    if(path==='/api/community/search') return {appid:body.appid,found:1,results:[{repo:'Auiowu/ManifestAutoUpdate',status:'found',kind:'both',lua:1,manifests:1,updated_at:'离线示例',candidate:'demo:'+body.appid,can_preview:true},{repo:'Satisl/MAU',status:'absent',detail:'离线示例：无该游戏分支'},{repo:'SteamAutoCracks/ManifestHub',status:'error',detail:'离线示例：GitHub 限流'}]};
    if(path==='/api/package/preview')return preview(body,rows);
    if(path==='/api/package/community'){
      const appid=String(body.candidate||'').match(/^demo:(\d{1,12})$/)?.[1];if(!appid)throw new Error('候选已过期');const r=await preview({data:encode(sample(appid)),filename:'community.zip',appid},rows);r.source='社区获取演示（未联网）';return r;
    }
    if(path==='/api/package/apply'){
      const p=plans.get(body.token);if(!p)throw new Error('预检已过期');const allowed=p.result.games.filter((g)=>body.replace||!configs.has(g.appid));if(!allowed.length)throw new Error('请勾选替换已有配置');
      const undo='demo-backup-'+(++seq);const saved={ids:allowed.map((g)=>g.appid),needed:new Set(allowed.flatMap((g)=>g.needed)),rows:JSON.parse(JSON.stringify(rows)),configs:new Map(configs),manifests:new Map(manifests)};backups.set(undo,saved);
      allowed.forEach((g)=>{configs.set(g.appid,p.files.get(g.appid+'.lua'));g.needed.forEach((n)=>{if(p.files.has(n))manifests.set(n,p.files.get(n));});let row=rows.find((r)=>r.appid===g.appid);if(!row){row={appid:g.appid,name:'App ID '+g.appid,installed:false,lua:true};rows.unshift(row);}Object.assign(row,{depots:g.depots,manifests:g.needed.filter((n)=>manifests.has(n)).length,attention:!!g.missing,status_note:g.missing?'已替换社区 Lua；仍缺少匹配清单。':'社区配置已导入；等待 Steam 验证。',mtime:Date.now()/1000});});plans.delete(body.token);
      saved.after=new Map(saved.ids.map((id)=>[id,JSON.stringify(rows.find((r)=>r.appid===id))]));
      return {ok:true,games:allowed.map((g)=>g.appid),files:p.files.size,undo,message:'已导入 '+allowed.length+' 个游戏的配置；重启 Steam 后查看'};
    }
    if(path==='/api/package/undo'){
      const b=backups.get(body.undo);if(!b)throw new Error('备份不存在或已经撤销');
      if(b.ids.some((id)=>JSON.stringify(rows.find((r)=>r.appid===id))!==b.after.get(id)))throw new Error('导入后配置发生变化；为保留后续修改，本次不能直接撤销');
      for(const id of b.ids){const at=rows.findIndex((r)=>r.appid===id),old=b.rows.find((r)=>r.appid===id);if(old)rows.splice(at,1,old);else if(at>=0)rows.splice(at,1);if(b.configs.has(id))configs.set(id,b.configs.get(id));else configs.delete(id);}
      for(const name of b.needed){if(b.manifests.has(name))manifests.set(name,b.manifests.get(name));else manifests.delete(name);}
      backups.delete(body.undo);return {ok:true,message:'已撤销导入，恢复原有配置'};
    }
    if(path==='/api/package/export'){
      const files=new Map(),games=[],missing=[];for(const id of body.appids){const data=configs.get(id);if(!data)throw new Error('找不到游戏配置');files.set('games/'+id+'.lua',data);games.push({appid:id});references(decoder.decode(data)).forEach((n)=>{if(manifests.has(n))files.set('manifests/'+n,manifests.get(n));else missing.push(n);});}files.set('package.json',JSON.stringify({format:'steam-unlock-package',version:1,games,missing}));return {data:encode(zip(files)),filename:'steam-unlock-demo.zip',games,missing};
    }
  }
  function sample(appid='1145350') { const text=lua(appid,2),files=new Map([['community/game.lua',text],['README.txt','离线演示，不包含真实游戏数据。']]);references(text).forEach((n)=>files.set('community/depotcache/'+n,'DEMO MANIFEST: '+n));return zip(files); }
  window.suPreviewPackages={reset,request,demoFile:()=>new File([sample()],'community-hades.zip',{type:'application/zip'}),zip,encode};
})();
