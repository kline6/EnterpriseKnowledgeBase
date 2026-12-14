// Local preview only: build_preview.py runs this from ui with the locked local dependencies.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import vm from 'node:vm'
import crypto from 'node:crypto'
import {parse} from 'acorn'
const [stage,app]=process.argv.slice(2)
const root=path.join(stage,'dist',app)
const folder=path.join(root,'assets')
const map=new Map()
const publicFiles=new Set()
for(const name of fs.readdirSync(folder)){
 if(!name.endsWith('.js'))continue
 const file=path.join(folder,name)
 const code=fs.readFileSync(file,'utf8')
 assert(code.length>0)
 map.set(file,new vm.SourceTextModule(code,{identifier:file}))
}
let refs=0
function resolve(id,requestor){
 assert(id.startsWith('./')||id.startsWith('../')||id.startsWith('/'+app+'/assets/'),'unexpected bare link '+id+' at '+requestor.identifier)
 const resolved=id.startsWith('/')?path.join(root,id.slice(app.length+2)):path.resolve(path.dirname(requestor.identifier),id)
 const target=map.get(resolved)
 assert(target,'missing '+id+' at '+requestor.identifier)
 refs++
 return target
}
for(const m of map.values())if(m.status==='unlinked')await m.link(resolve)
assert([...map.values()].every(m=>m.status==='linked'))
const html=fs.readFileSync(path.join(root,'index.html'),'utf8')
const assets=[...html.matchAll(/(?:src|href)=["']\/[^/]+\/([^"']+)["']/g)].map(r=>r[1])
for (const name of assets){
 assert(fs.existsSync(path.join(root,name)),name)
 publicFiles.add(name)
}
assert(assets.some(x=>x.endsWith('.js'))&&assets.some(x=>x.endsWith('.css')))
let dynamic=0
const pool=[...map.keys()]
for(const f of pool){
 const code=fs.readFileSync(f,'utf8')
 if(!code.includes('import('))continue
 const tree=parse(code,{sourceType:'module',ecmaVersion:'latest'})
 const walk=[tree]
 while(walk.length){
  const x=walk.pop()
  if(x.type==='ImportExpression' && x.source?.type==='Literal'){
    resolve(x.source.value,map.get(f))
    dynamic++
  }
  for(const key in x){
   if(key==='loc')continue
   const children=Array.isArray(x[key])?x[key]:[x[key]]
   for(const item of children)if(item&&typeof item==='object'&&item.type)walk.push(item)
  }
 }
}
const wk=fs.readdirSync(folder).find(x=>/^pdf\.worker\.min-.*\.mjs$/.test(x))
assert(wk)
const workerHash=crypto.createHash('sha256').update(fs.readFileSync(path.join(folder,wk))).digest('hex')
assert.equal(workerHash,'b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31')
console.log(JSON.stringify({app,files:map.size,links:refs,dynamic,worker:wk,critical:publicFiles.size,peakMiB:Math.round(process.resourceUsage().maxRSS/1024)}))
