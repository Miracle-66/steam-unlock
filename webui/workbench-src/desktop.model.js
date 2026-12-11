'use strict';
const make = (id,name,cover,art,genre,aliases,installed,local,hub,dlc=[]) => ({id,name,cover,art,genre,aliases,installed,local,hub,dlc:dlc.map(([name,included])=>({name,included})),lua:null,source:'本地配置',checked:null,updated:0});
const catalog = [
  make('1145350','Hades II','HADES II','hades','动作 Roguelike','哈迪斯 2 hades 2',false,41,41,[]),
  make('367520','空洞骑士','HOLLOW KNIGHT','hollow','银河恶魔城','hollow knight',true,26,27,[['示例扩展 A',true],['示例扩展 B',false],['示例扩展 C',true]]),
  make('413150','星露谷物语','STARDEW VALLEY','stardew','农场模拟','stardew valley 星露谷',true,32,32,[]),
  make('620','传送门 2','PORTAL 2','portal','解谜','portal 2 传送门2',true,18,18,[]),
  make('1245620','艾尔登法环','ELDEN RING','elden','动作角色扮演','法环 elden ring',false,50,51,[['示例扩展 A',false]]),
  make('504230','蔚蓝','CELESTE','celeste','平台跳跃','celeste',true,14,14,[]),
  make('105600','泰拉瑞亚','TERRARIA','terraria','沙盒','terraria 泰拉',false,0,23,[])
];
const snapshotLabel = v => v ? '示例 #' + v : '未准备';
const expectedVersion = g => Math.max(g.hub, g.id === '1145350' ? 42 : g.local);
const needsUpdate = g => g.local < expectedVersion(g);
const cloneGame = g => ({...g,dlc:g.dlc.map(x=>({...x}))});
const library = new Map(catalog.slice(0,6).map((g,i)=>[g.id,{...cloneGame(g),updated:6-i}]));
const findGame = id => library.get(id) || catalog.find(g=>g.id===id);
const events = [
  {kind:'info',game:'应用',text:'桌面预览已启动。除手动打开外部来源外，本页不发出网络请求。',time:now()},
  {kind:'warn',game:'Hades II',text:'本地示例快照早于已知版本；请先从 Hub 检查。',time:now()}
];
const defaultSources = Object.freeze([
  {name:'ManifestAutoUpdate', url:'https://github.com/Auiowu/ManifestAutoUpdate/branches/all?query={appid}'},
  {name:'MAU', url:'https://github.com/Satisl/MAU/branches/all?query={appid}'}
]);
function now(){return new Date().toLocaleTimeString('zh-CN',{hour12:false});}
function sourceUrl(template,id){
  if(typeof template!=='string'||template.length>400||!template.includes('{appid}')||!/^\d+$/.test(String(id)))return null;
  try{const u=new URL(template.replaceAll('{appid}',encodeURIComponent(String(id))));return u.protocol==='https:'&&!u.username&&!u.password?u.href:null;}catch{return null;}
}
function validSources(sources){return Array.isArray(sources)&&sources.length===2&&sources.every(x=>typeof x?.name==='string'&&x.name.trim()&&x.name.length<=32&&sourceUrl(x.url,'1145350'));}
function previewDefaultTheme(){return document.documentElement.classList?.contains('shelf-layout')?'dark':'system';}
function readPreferences(){try{const p=JSON.parse(localStorage.getItem('steam-unlock.preview.preferences.v1'));return {theme:['system','dark','light'].includes(p?.theme)?p.theme:previewDefaultTheme(),sources:validSources(p?.sources)?p.sources:defaultSources};}catch{return {theme:previewDefaultTheme(),sources:defaultSources};}}
const preferences=readPreferences();
function selectEvents(query='',level='all'){
  const term=query.trim().toLocaleLowerCase();
  return events.filter(e=>(level==='all'||(level==='info'?['ok','info','active'].includes(e.kind):e.kind===level))&&`${e.time} ${e.game} ${e.text}`.toLocaleLowerCase().includes(term));
}
const model = {id:catalog[0].id,query:'',steam:true,kernel:false,key:'unset',dialog:null,flow:null,busy:null,dock:false,search:null};
const canHub = () => model.key === 'valid';
const ready = () => model.steam && model.kernel && canHub();
const setupDone = () => Number(model.steam)+Number(model.kernel)+Number(canHub());
const keyText = () => ({unset:'未设置',valid:'有效',expired:'已过期',error:'验证失败'})[model.key];
function matches(g,q){return `${g.name} ${g.cover} ${g.aliases} ${g.id}`.toLowerCase().includes(q);}
function listGames(){return [...library.values()].filter(g=>matches(g,model.query.trim().toLowerCase())).sort((a,b)=>b.updated-a.updated);}
function searchCatalog(raw){const q=raw.trim().toLowerCase();if(!q)return [];const id=q.match(/^\d+$/)?.[0]||q.match(/^https?:\/\/store\.steampowered\.com\/app\/(\d+)(?:[/?#]|$)/)?.[1];return id?catalog.filter(g=>g.id===id):catalog.filter(g=>matches(g,q));}
function checkSnapshot(g){
  if(!canHub())return 'blocked';
  g.checked=g.hub>g.local?'update':needsUpdate(g)?'missing':'current';
  return g.checked;
}
function proposeSnapshot(g,source){
  if(source==='hub'&&(!canHub()||g.hub<=g.local))return null;
  if(source==='community'&&g.id!=='1145350')return null;
  return {id:g.id,source,from:g.local,to:source==='hub'?g.hub:42};
}
function applySnapshot(plan){
  const g=library.get(plan.id);
  if(!g||g.local!==plan.from||plan.to<=g.local||(plan.source==='hub'&&!canHub()))return false;
  g.local=plan.to;g.source=plan.source==='hub'?'ManifestHub（模拟）':'社区候选（模拟）';g.checked='current';return true;
}
function addToLibrary(id){
  if(library.has(id))return library.get(id);
  const candidate=catalog.find(g=>g.id===id);if(!candidate||!ready())return null;
  const g=cloneGame(candidate);g.local=g.hub;g.updated=Date.now();g.source='ManifestHub（模拟）';library.set(id,g);return g;
}
function exampleLua(g){return g.lua ?? `-- 离线预览：${g.name}\n-- 本地快照：${snapshotLabel(g.local)}\n-- 这是占位内容，不生成真实 Steam 配置。`;}
