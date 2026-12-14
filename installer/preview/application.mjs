// Local preview only: build_preview.py runs this from ui with the locked local dependencies.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import {build,loadConfigFromFile} from 'vite'
const [stage,app]=process.argv.slice(2)
const mode=app==='admin'?'production':'chat'
assert(['admin','chat'].includes(app))
const table=JSON.parse(fs.readFileSync(path.join(stage,'vendor.json')))
const vendorFiles=fs.readdirSync(path.join(stage,'vendor'))
const outDir=path.join(stage,'dist',app)
assert(!fs.existsSync(outDir))
const {config}=await loadConfigFromFile({command:'build',mode},'./vite.config.ts',undefined,'error',undefined,'runner')
assert.equal(config.base,'/'+app+'/')
assert.equal(config.build.rollupOptions.input,app+'.html')
const plugins=config.plugins.filter(p=>p?.name!=='rename-html')
assert.equal(plugins.length,config.plugins.length-1)
const isVendor=id=>Object.hasOwn(table,id)
const {output}=await build({...config,configFile:false,mode,logLevel:'error',plugins,
 build:{...config.build,outDir,write:true,emptyOutDir:false,reportCompressedSize:false,
   rollupOptions:{...config.build.rollupOptions,maxParallelFileOps:12,
     external:id=>isVendor(id),
     output:{...config.build.rollupOptions.output,paths:id=>isVendor(id)?'./'+table[id].name:id},
   }
 }})
const vendorNames=new Set(Object.values(table).map(v=>v.name))
const names=new Set(output.map(f=>f.fileName))
const chunks=output.filter(f=>f.type==='chunk')
const entry=chunks.find(f=>f.isEntry)
const seen=new Set()
for(const f of chunks){
  assert.equal(path.dirname(f.fileName),'assets')
  for(const refs of [f.imports,f.dynamicImports,f.implicitlyLoadedBefore,
                    f.viteMetadata?.importedCss,f.viteMetadata?.importedAssets]){
   for(const ref of refs??[]) {
     if(isVendor(ref)||vendorNames.has(path.basename(ref)))continue
     assert(names.has(ref),'Missing build dependency: '+ref)
   }
  }
  for(const [ref,bindings] of Object.entries(f.importedBindings??{})){
    const id=isVendor(ref)?ref:Object.keys(table).find(i=>table[i].name===path.basename(ref))
    if(!id)continue
    for(const name of bindings)assert(name==='*'||table[id].exports.includes(name),id+' missing '+name)
  }
  for(const name of vendorNames)if(f.code.includes(name))seen.add(name)
}
assert(seen.has(table.vue.name) && seen.has(table['vue-router'].name),'Vue and router must be included')
const copy=path.join(outDir,'assets')
for(const file of vendorFiles){
 assert.match(file,/^(lib\d+|v)-[a-zA-Z0-9_-]{8}\.js$/)
 fs.copyFileSync(path.join(stage,'vendor',file),path.join(copy,file),fs.constants.COPYFILE_EXCL)
}
const html=path.join(outDir,app+'.html')
const index=fs.readFileSync(html,'utf8')
assert(index.includes('<title>Kline</title>')&&index.includes(config.base+entry.fileName))
fs.renameSync(html,path.join(outDir,'index.html'))
const worker=output.find(f=>/^assets\/pdf\.worker\.min-.*\.mjs$/.test(f.fileName))
assert(worker && chunks.some(f=>f.code.includes(path.basename(worker.fileName))))
const digest=crypto.createHash('sha256').update(fs.readFileSync(path.join(outDir,worker.fileName))).digest('hex')
assert.equal(digest,'b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31')
const modules=Object.keys(Object.assign({},...chunks.map(c=>c.modules))).map(x=>x.replaceAll('\\','/'))
for(const required of ['src/App.vue','src/'+(app==='admin'?'main':'chat')+'.ts','src/components/ai-chat/component/knowledge-source-component/ParagraphDocumentContent.vue']){
 assert(modules.some(m=>m.endsWith('/'+required)),'missing source '+required)
}
if(app==='admin')for(const required of ['src/views/home/index.vue','src/views/login/index.vue','src/router/index.ts','src/views/system/role/index.vue','src/views/system/workspace/index.vue','src/views/document/UploadDocument.vue']){
 assert(modules.some(m=>m.endsWith('/'+required)),'missing admin source '+required)
}
console.log(JSON.stringify({app,entry:entry.fileName,main:Buffer.byteLength(entry.code),chunks:chunks.length,outputs:output.length,modules:modules.length,vendors:seen.size,worker:worker.fileName,peakMiB:Math.round(process.resourceUsage().maxRSS/1024)}))
