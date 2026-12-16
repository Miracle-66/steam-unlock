'use strict';
/* Node 标准库：从实际项目文件打包源码，不需要 Python、Git 或 payload。 */
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const zlib = require('node:zlib');
const root = path.resolve(__dirname, '..');
const files = new Map();
const hash = (data) => crypto.createHash('sha256').update(data).digest('hex');
function add(name) {
  const file = path.join(root, name);
  if (!fs.statSync(file).isFile()) throw new Error('Missing source file: '+name);
  files.set(name.replaceAll('\\','/'), fs.readFileSync(file));
}
for (const name of ['agent.py','app_web.py','steam_client.py','steam_manifest_cli.py','trainer_manager.py','workshop_watch.py','library_packages.py','community_sources.py','build.bat','start.bat','download_manifest.bat','update_all.bat','SteamUnlock.spec','SteamUnlock.manifest','README.md','待办.md','ARCHITECTURE.md','UPDATES.md','requirements-build.txt','.gitignore','.gitattributes']) add(name);
for (const name of ['tools/archive_game.py','tools/fill_dlc.py','tools/watch_manifest.py']) add(name);
for (const name of ['workbench.html','workbench.live.js','legacy/index.html','legacy/app.css','legacy/icons.js','legacy/app.js','legacy/workspace.js','legacy/preview.js','legacy/preview-packages.js']) add('webui/'+name);
for (const name of ['check_build.py','build_release.py','package-source.cjs','build-preview.cjs','build-workbench.cjs']) add('scripts/'+name);
function walk(dir, accept, descend=()=>true) {
  for (const entry of fs.readdirSync(path.join(root,dir),{withFileTypes:true})) {
    const name = dir+'/'+entry.name;
    if (entry.isDirectory() && descend(name)) walk(name,accept,descend);
    else if (entry.isFile() && accept(name)) add(name);
  }
}
walk('docs', name=>/\.(md|png)$/i.test(name));
walk('extension', name=>/\.(js|json|ico|png)$/i.test(name));
walk('preview-shell', name=>/\.(cs|ps1|manifest|md|css|html|js)$/i.test(name),()=>false);
walk('webui/workbench-src', name=>/\.(css|html|js|txt)$/i.test(name),()=>false);
walk('_check', name=>/\.(py|cjs|ps1)$/i.test(name) && !/^_check\/archive\//.test(name),()=>false);
// Only these explicit, synthetic Steam fixtures; do not include test profiles or caches.
walk('_check/fakesteam', name=>/^_check\/fakesteam\/(?:config\/(?:lua|stplug-in)\/\d+\.lua|steamapps\/appmanifest_\d+\.acf|depotcache\/\d+_\d+\.manifest)$/.test(name),
  name=>/^(?:_check\/fakesteam\/config(?:\/(?:lua|stplug-in))?|_check\/fakesteam\/(?:steamapps|depotcache))$/.test(name));
for (const name of ['agent.py','webui/workbench.html','webui/workbench.live.js','webui/workbench-src/unified.src.html','webui/workbench-src/lucide-LICENSE.txt','preview-shell/WindowChrome.cs','preview-shell/Preview.manifest','preview-shell/build.ps1','scripts/build-workbench.cjs','待办.md','build.bat']) {
  if(!files.has(name)) throw new Error('Required source missing: '+name);
}
files.set('SOURCE_PACKAGE.json',Buffer.from(JSON.stringify({
  format:'steam-unlock-source',version:2,created_utc:new Date().toISOString(),source:'local-filesystem',
  entry:'agent.py',webui:'webui/workbench.html',legacy_route:'/legacy',build:'build.bat',
  workbench_build:'scripts/build-workbench.cjs',offline_shell_build:'preview-shell/build.ps1',
  payload_included:false,build_outputs_included:false,
  docs:['README.md','待办.md','UPDATES.md','docs/BUILD_WINDOWS.md','docs/STEAM_TERMS.md','docs/DEVELOPMENT_HANDOFF.md']
},null,2)+'\n'));
files.set('SOURCE_FILES.sha256',Buffer.from([...files].sort(([a],[b])=>a.localeCompare(b)).map(([name,data])=>hash(data)+'  '+name).join('\n')+'\n'));
function crc32(data) {let c=0xffffffff;for(const byte of data){c^=byte;for(let n=0;n<8;n++)c=(c>>>1)^((c&1)?0xedb88320:0);}return(c^0xffffffff)>>>0;}
const chunks=[], central=[];let offset=0;
for (const [name,data] of [...files].sort(([a],[b])=>a.localeCompare(b))) {
  const filename=Buffer.from('steam-unlock/'+name), packed=zlib.deflateRawSync(data), crc=crc32(data);
  const h=Buffer.alloc(30+filename.length);h.writeUInt32LE(0x04034b50,0);h.writeUInt16LE(20,4);h.writeUInt16LE(0x800,6);h.writeUInt16LE(8,8);h.writeUInt16LE(33,12);h.writeUInt32LE(crc,14);h.writeUInt32LE(packed.length,18);h.writeUInt32LE(data.length,22);h.writeUInt16LE(filename.length,26);filename.copy(h,30);
  const ch=Buffer.alloc(46+filename.length);ch.writeUInt32LE(0x02014b50,0);ch.writeUInt16LE(20,4);ch.writeUInt16LE(20,6);ch.writeUInt16LE(0x800,8);ch.writeUInt16LE(8,10);ch.writeUInt16LE(33,14);ch.writeUInt32LE(crc,16);ch.writeUInt32LE(packed.length,20);ch.writeUInt32LE(data.length,24);ch.writeUInt16LE(filename.length,28);ch.writeUInt32LE(offset,42);filename.copy(ch,46);
  chunks.push(h,packed);central.push(ch);offset+=h.length+packed.length;
}
const end=Buffer.alloc(22),size=central.reduce((n,b)=>n+b.length,0);end.writeUInt32LE(0x06054b50,0);end.writeUInt16LE(files.size,8);end.writeUInt16LE(files.size,10);end.writeUInt32LE(size,12);end.writeUInt32LE(offset,16);
const zip=Buffer.concat([...chunks,...central,end]);
const stamp=new Date().toISOString().replace(/[-:]/g,'').replace('T','-').slice(0,15);
const out=path.resolve(process.argv[2]||path.join(root,'releases','steam-unlock-source-'+stamp+'.zip'));
fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out,zip,{flag:'wx'});
fs.writeFileSync(out+'.sha256',hash(zip)+'  '+path.basename(out)+'\n',{flag:'wx'});
console.log(JSON.stringify({archive:out,files:files.size,bytes:zip.length,sha256:hash(zip)}));
