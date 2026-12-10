'use strict';
/* 单文件预览适配器的导入 / 撤销回归，仅内存，不访问 Steam 或网络。 */
const assert = require('node:assert/strict');
global.window = {};
require('../webui/preview-packages.js');
const adapter = window.suPreviewPackages;
const rows = [{appid:'1145350',name:'Hades II',attention:true,manifests:1},{appid:'413150',name:'Stardew Valley',manifests:0}];
const original = JSON.stringify(rows[0]);
adapter.reset(rows);
async function main() {
  const file = adapter.demoFile();
  const body = {filename:file.name,data:adapter.encode(new Uint8Array(await file.arrayBuffer())),appid:'1145350'};
  await assert.rejects(adapter.request('/api/package/preview',{...body,appid:'99'},rows),/当前选择/);
  const plan = await adapter.request('/api/package/preview',body,rows);
  assert.equal(plan.ignored,1); assert.equal(plan.games[0].changed_refs,1); assert.equal(plan.missing.length,0);
  const applied = await adapter.request('/api/package/apply',{token:plan.token,replace:true},rows);
  assert.match(rows[0].status_note,/社区配置/);
  rows[1].status_note='later unrelated update';
  await adapter.request('/api/package/undo',{undo:applied.undo},rows);
  assert.equal(JSON.stringify(rows[0]),original); assert.equal(rows[1].status_note,'later unrelated update');
  const p2 = await adapter.request('/api/package/preview',body,rows);
  const a2 = await adapter.request('/api/package/apply',{token:p2.token,replace:true},rows);
  rows[0].status_note='later edit to same game';
  await assert.rejects(adapter.request('/api/package/undo',{undo:a2.undo},rows),/后续修改/);
  const out = await adapter.request('/api/package/export',{appids:['1145350']},rows);
  assert.equal(Buffer.from(out.data,'base64').readUInt32LE(0),0x04034b50);
  const keyed = "--[[notes\nblock comments\n]]\naddappid (99,1,'"+'a'.repeat(64)+"');\nsetManifestid (100,'1234567890123');\n";
  const p3 = await adapter.request('/api/package/preview',{filename:'community.lua',data:Buffer.from(keyed).toString('base64')},rows);
  assert.equal(p3.games[0].appid,'99'); assert.equal(p3.missing.length,1);
  console.log('PASS 6 preview package scenarios / FAIL 0');
}
main().catch((error)=>{console.error(error);process.exitCode=1;});
