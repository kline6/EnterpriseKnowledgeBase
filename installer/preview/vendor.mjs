// Local preview only: build_preview.py runs this from ui with the locked local dependencies.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import esbuild from 'esbuild'
const tmp=path.resolve(process.argv.at(-1))
const out=path.join(tmp,'vendor')
assert(!fs.existsSync(out))
const normal=[
 'vue','vue-router','vue-i18n','pinia','vue-demi','@vueuse/core','element-plus/es/utils/index','@element-plus/icons-vue',
 '@codemirror/lang-json','@codemirror/lang-python','@codemirror/lint','@codemirror/theme-one-dark',
 'vue-codemirror','md-editor-v3','echarts','pdfjs-dist/legacy/build/pdf.mjs','jspdf','@antv/layout'
]
const withDefault=[
 'element-plus','element-plus/es/locale/lang/en','element-plus/es/locale/lang/zh-cn','element-plus/es/locale/lang/zh-tw',
 'mermaid','katex','highlight.js'
]
const specs=[...normal,...withDefault]
const lock=JSON.parse(fs.readFileSync('package-lock.json')).packages
for(const spec of [...specs,'vite','esbuild']){
 const pkg='node_modules/'+spec.split('/').slice(0,spec.startsWith('@')?2:1).join('/')
 assert.equal(JSON.parse(fs.readFileSync(pkg+'/package.json')).version,lock[pkg]?.version)
}
const entries=Object.fromEntries(specs.map((name,i)=>['lib'+i,'kline-preview:'+name]))
const result=await esbuild.build({entryPoints:entries,bundle:true,format:'esm',platform:'browser',target:'es2022',
 mainFields:['browser','module','main'], conditions:['module','browser','production'],
 define:{'process.env.NODE_ENV':'"production"',__VUE_OPTIONS_API__:'true',__VUE_PROD_DEVTOOLS__:'false',__VUE_PROD_HYDRATION_MISMATCH_DETAILS__:'false'},
 treeShaking:true,minify:true,write:false,metafile:true,legalComments:'inline',logLevel:'error',
 outdir:out,entryNames:'[name]-[hash]',chunkNames:'v-[hash]',splitting:true,
 plugins:[{name:'kline-review',setup(b){
  b.onResolve({filter:/^kline-preview:/},({path})=>({path:path.slice(14),namespace:'locked'}))
  b.onLoad({filter:/.*/,namespace:'locked'},({path})=>({
    contents:'export * from '+JSON.stringify(path)+';'+(withDefault.includes(path)?'export {default} from '+JSON.stringify(path)+';':''),
    resolveDir:process.cwd(),loader:'js'
  }))
 }}]})
const table={},dir=path.resolve('node_modules')+path.sep
for(const i of Object.keys(result.metafile.inputs)){
 if(i.startsWith('locked:'))continue
 assert(path.resolve(i).startsWith(dir),'non-vendor input '+i)
}
for(const [name,o] of Object.entries(result.metafile.outputs)){
 assert(name.endsWith('.js')&& !o.cssBundle && o.imports.every(x=>!x.external),'unreviewed CSS or external: '+name)
 if(o.entryPoint?.startsWith('locked:')){
   const spec=o.entryPoint.slice(7)
   if(withDefault.includes(spec)) assert(o.exports.includes('default'),spec)
   table[spec]={name:path.basename(name),exports:o.exports}
 }
}
assert.deepEqual(Object.keys(table).sort(),specs.sort())
fs.mkdirSync(out)
for(const f of result.outputFiles){
 assert.equal(path.dirname(f.path),out)
 assert.match(path.basename(f.path),/^(lib\d+|v)-[a-zA-Z0-9_-]{8}\.js$/)
 fs.writeFileSync(f.path,f.contents,{flag:'wx'})
}
fs.writeFileSync(path.join(tmp,'vendor.json'),JSON.stringify(table),{flag:'wx'})
console.log(JSON.stringify({inputs:Object.keys(result.metafile.inputs).length,entries:Object.keys(table).length,chunks:result.outputFiles.length,bytes:result.outputFiles.reduce((a,c)=>a+c.contents.byteLength,0),peak:Math.round(process.resourceUsage().maxRSS/1024),warnings:result.warnings.map(x=>x.id)}))
