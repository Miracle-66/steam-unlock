'use strict';
const ux={dropTarget:null,drag:null,loadFile:0};
function resizeLog(height){
  const stage=$('main').parentElement,available=stage.clientHeight-$('setupStrip').offsetHeight-$('openDock').closest('footer').offsetHeight;
  const max=Math.max(110,Math.min(380,available-120)),value=Math.max(110,Math.min(max,Math.round(height)));
  $('app').style.setProperty('--u-dock-height',value+'px');$('uDockGrip').setAttribute('aria-valuemax',max);$('uDockGrip').setAttribute('aria-valuenow',value);
}
function syncLogGrip(){const grip=$('uDockGrip');grip.hidden=!model.dock;if(model.dock)resizeLog($('dock').offsetHeight);}
function bindLogGrip(){const grip=$('uDockGrip');
  const end=()=>{ux.drag=null;delete grip.dataset.dragging;delete $('app').dataset.resizing;};
  grip.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();grip.focus({preventScroll:true});ux.drag={y:e.clientY,height:$('dock').offsetHeight};grip.setPointerCapture(e.pointerId);grip.dataset.dragging='true';$('app').dataset.resizing='true';});
  grip.addEventListener('pointermove',e=>{if(ux.drag&&grip.hasPointerCapture(e.pointerId))resizeLog(ux.drag.height+ux.drag.y-e.clientY);});
  grip.addEventListener('lostpointercapture',end);grip.addEventListener('pointercancel',end);
  grip.addEventListener('keydown',e=>{if(!['ArrowUp','ArrowDown','Home','End'].includes(e.key))return;e.preventDefault();resizeLog(e.key==='Home'?110:e.key==='End'?380:$('dock').offsetHeight+(e.key==='ArrowUp'?16:-16));});
  grip.addEventListener('dblclick',()=>resizeLog(185));
  window.addEventListener('resize',()=>{if(model.dock)resizeLog($('dock').offsetHeight);});
}
function setDropTarget(target){
  if(ux.dropTarget===target)return;
  if(ux.dropTarget){delete ux.dropTarget.dataset.dropTarget;const desc=ux.dropTarget.querySelector('small');if(desc&&desc.dataset.before!==undefined){desc.textContent=desc.dataset.before;delete desc.dataset.before;}}
  ux.dropTarget=target;
  if(target){target.dataset.dropTarget='true';const desc=target.querySelector('small');if(desc){desc.dataset.before=desc.textContent;desc.textContent='松开以预览 Lua';}}
}
const hasFileDrag=e=>Array.from(e.dataTransfer?.types||[]).includes('Files');
async function previewDroppedLua(file,id){
  if(!file||!/\.lua$/i.test(file.name)||file.size>1024*1024){notice('请只拖入一个不超过 1 MB 的 .lua 文件。');return;}
  const step=++ux.loadFile,modalGeneration=generation;let text;
  try{text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());if(!text.trim()||text.includes('\u0000'))throw Error('invalid');}
  catch{if(ux.loadFile===step)notice('无法读取文件，请使用非空的 UTF-8 Lua 文本。');return;}
  if(ux.loadFile!==step||generation!==modalGeneration||u.page!=='lib'||$('dialog').open||!library.has(id))return;
  // Capture the target from the drop, never from a newer selection.
  model.id=id;u.preferred=id;u.detailId=id;
  $('gameList').querySelector('[aria-current=true]')?.removeAttribute('aria-current');$('gameList').querySelector(`[data-game="${id}"]`)?.setAttribute('aria-current','true');
  open('replace',{id,text,preview:true});event('info',library.get(id).name,'已预览拖入的 Lua 文本，尚未替换。');
}
function bindCardDrop(){const grid=$('gameList');
  document.addEventListener('dragover',e=>{if(hasFileDrag(e))e.preventDefault();});
  document.addEventListener('drop',e=>{if(hasFileDrag(e))e.preventDefault();});
  grid.addEventListener('dragover',e=>{if(!hasFileDrag(e)||$('dialog').open)return;const to=e.target.closest('[data-game]');e.preventDefault();if(e.dataTransfer)e.dataTransfer.dropEffect=to?'copy':'none';setDropTarget(to);});
  grid.addEventListener('dragleave',e=>{if(!e.relatedTarget||!grid.contains(e.relatedTarget))setDropTarget(null);});
  grid.addEventListener('drop',e=>{if(!hasFileDrag(e))return;e.preventDefault();const to=e.target.closest('[data-game]'),files=e.dataTransfer.files;setDropTarget(null);if(!to||$('dialog').open)return;if(files.length!==1){notice('一次只能预览一个 .lua 文件。');return;}previewDroppedLua(files[0],to.dataset.game);});
  window.addEventListener('blur',()=>setDropTarget(null));
  document.addEventListener('dragend',()=>setDropTarget(null));
}
function bindUnifiedInteractions(){
  const theme=$('uTheme');theme.value=preferences.theme;
  theme.addEventListener('change',()=>{preferences.theme=theme.value;setTheme();const saved=persistPreferences();notice(saved?'已切换界面主题。':'已切换主题，当前浏览器不允许保存。');});
  bindLogGrip();bindCardDrop();
}
