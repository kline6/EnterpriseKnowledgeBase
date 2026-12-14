// Offline preview: no router credentials, app backend, model, Markdown runtime or live integrations.
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'node:http'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
const root = fileURLToPath(new URL('..', import.meta.url))
const mocks = String.raw`import {h,reactive} from 'vue'
import common from '@/locales/lang/zh-CN/common.ts'
import aiChat from '@/locales/lang/zh-CN/ai-chat.ts'
import components from '@/locales/lang/zh-CN/components.ts'
import layout from '@/locales/lang/zh-CN/layout.ts'
import login from '@/locales/lang/zh-CN/views/login.ts'
import {ElMessageBox} from 'element-plus'
export const params = new URLSearchParams(location.search)
export const t=key=>key.split('.').reduce((o,k)=>o?.[k],{common,aiChat,components,layout,views:{login}}) || key
const noop=()=>{}
const history=['新成员入职指南','整理客户访谈要点','项目周报怎么写？','如何申请出差报销','产品发布前检查事项','查找团队共享文档','会议纪要与后续安排','设计规范的更新流程'].map((abstract,i)=>({abstract,id:'demo-'+i}))
const records=[{problem_text:'新同事入职第一天要做哪些准备？',answer_text:'可以先从三件事开始：领取办公设备、开通工作账号、认识协作伙伴。\n\n上午先去前台领取电脑和门禁卡，登录企业邮箱。下午和负责人确认本周的工作安排，约一次简短的团队介绍。',create_time:'2026-01-01',id:'r1'}]
const ok=data=>Promise.resolve({data})
export const api={
  pageChat:()=>ok({records:history.slice(),total:history.length}),
  pageChatRecord:()=>ok({records:records.slice(),total:records.length}),
  getShareLink:()=>ok({abstract:history[0].abstract,chat_record_list:records}),
  clearChat:()=>{history.splice(0);return ok(true)},deleteChat:id=>{const i=history.findIndex(x=>x.id===id);if(i>=0)history.splice(i,1);return ok(true)},
  modifyChat:()=>ok(true)
}
// One fictional, document-local account. Never store values in the URL, cookies or Web Storage.
const original='Kline-Demo-26'
let current=original
export const account=reactive({
  username:'example', signedIn:true, changed:false, notice:'',
  get hint(){return this.changed ? '请输入刚才设置的示例密码。' : '初始示例密码：'+original},
  logout(){
    this.signedIn=false
    this.notice='已退出示例账号。'
    return Promise.resolve()
  },
  login(name,value){
    if (name!==this.username || value!==current) return false
    this.notice=''
    this.signedIn=true
    return true
  },
  change(oldPassword, nextPassword, confirmation){
    if (!this.signedIn || oldPassword!==current) return '当前示例密码不正确。'
    if (nextPassword.length<6 || nextPassword.length>20 || !nextPassword.trim()) return '新示例密码需为 6 至 20 个字符。'
    if (nextPassword!==confirmation) return '两次输入的新示例密码不一致。'
    if (nextPassword===current) return '请使用不同的新示例密码。'
    current=nextPassword
    this.changed=true
    this.notice='示例密码已更新，请重新登录。'
    this.signedIn=false
    return ''
  },
})
const user={
  chat_profile:{authentication:true,authentication_type:'login'},
  chatUserProfile:{source:'LOCAL',nick_name:'示例用户',username:account.username},
  logout:()=>account.logout()
}
export const store=()=>({common:{isMobile:()=>params.get('mode')==='mobile',toggleDevice:noop},chatUser:user,theme:{isDefaultTheme:()=>true}})
export const ChatManagement={getActiveByChatId:()=>[]}
export const isAppIcon=()=>false, getImgUrl=()=>'',downloadByURL=noop,getFileUrl=()=>'',getAttrsArray=()=>[],copyClick=noop,iconComponent=()=>null
export const MsgConfirm=(title,msg,o)=>ElMessageBox.confirm(msg,title,o), MsgWarning=noop,MsgAlert=noop
export const useRoute=()=>({query:{},params:{link:'sample'}})
export const useRouter=()=>({push:to=>{
  if(to.name==='login') account.signedIn=false
  return Promise.resolve()
}})
export const empty={render(){return null}}
export const markdown={props:['source'],render(){return h('p',{class:'kline-md',style:{whiteSpace:'pre-wrap'}},this.source)}}
const listeners=new Map()
export const bus={on(k,v){listeners.set(k,v)},off(k){listeners.delete(k)},emit(k,v){listeners.get(k)?.(v)}}
export default noop
`
const entry = String.raw`import {createApp, h} from 'vue'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import '@/styles/index.scss'
import AppIcon from '@/components/app-icon/AppIcon.vue'
import LogoIcon from '@/components/logo/LogoIcon.vue'
import Pc from '@/views/chat/pc/index.vue'
import Mobile from '@/views/chat/mobile/index.vue'
import Embed from '@/views/chat/embed/index.vue'
import Share from '@/views/chat/Share.vue'
import PreviewAccount from 'chat-preview-account'
import { t, params, account } from 'mocks'
const component = {pc:Pc,mobile:Mobile,embed:Embed,share:Share}[params.get('mode')] ?? Pc
const profile = {
  id:'sample',name:'团队知识助手', show_history:params.get('history') !== 'hidden',show_share:true,
  show_avatar:true, show_user_avatar:false,
  prologue:'你好，今天想了解什么？',
  custom_theme: params.get('theme')==='custom' ? {theme_color:'#047857',header_font_color:'#ffffff'}:null
}
const app = createApp({render:()=>{
  if(component!==Share && !account.signedIn) return h(PreviewAccount,{login:true})
  return h(component,component===Share?{}:{application_profile:profile,applicationAvailable:true})
}})
app.use(ElementPlus)
app.config.globalProperties.$t=t
for(const [k,v] of Object.entries(icons))app.component(k,v)
for(const [k,v] of Object.entries({AppIcon,LogoIcon}))app.component(k,v)
app.mount('#app')
window.fixtureApp=app
`
const fake = {
  '@/stores': 'store',
  '@/api/chat/chat': 'api',
  '@/bus': 'bus',
  '@/components/markdown/MdRenderer.vue': 'markdown',
  '@/components/ai-chat/component/knowledge-source-component/index.vue': 'empty',
  '@/components/ai-chat/component/operation-button/index.vue': 'empty',
  '@/components/pdf-export/index.vue': 'empty',
}
const named = [
  '@/locales',
  '@/api/type/application',
  '@/workflow/icons/utils',
  '@/utils/common',
  '@/utils/message',
  '@/utils/array',
  '@/utils/clipboard',
  '@/api/application/application',
  'vue-router',
  '@/layout/hooks/useResize',
]
const plugin = {
  name: 'offline-chat-preview',
  enforce: 'pre',
  resolveId(id, importer) {
    // Only the offline preview plugin remaps these forms. Never submit to a real account API.
    if (
      id === 'chat-preview-account' ||
      id === '@/layout/layout-header/avatar/ResetPassword.vue' ||
      (id === './ResetPasswordDrawer.vue' &&
        importer?.split('?')[0].endsWith('/UserCenterDrawer.vue'))
    ) {
      return resolve(root, 'tests/chat-preview-account.vue')
    }
    if (id === 'fixture' || id === 'mocks' || id.startsWith('mock:')) return '\0' + id
    if (id === '@/components/ai-chat/index.vue') return resolve(root, 'tests/chat-preview.vue')
    if (id.includes('knowledge-source-component/') && id.endsWith('Content.vue'))
      return '\0mock:empty'
    if (fake[id]) return '\0mock:' + fake[id]
    if (named.includes(id)) return '\0mocks'
    if (id.startsWith('@/'))
      return this.resolve(resolve(root, 'src', id.slice(2)), undefined, { skipSelf: true })
  },
  load(id) {
    if (id === '\0fixture') return entry
    if (id === '\0mocks') return mocks
    if (id.startsWith('\0mock:')) return 'export { ' + id.slice(6) + ' as default } from "mocks"'
  },
}
export async function compile() {
  const out = await build({
    root,
    configFile: false,
    envFile: false,
    publicDir: false,
    logLevel: 'error',
    plugins: [plugin, vue()],
    css: {
      preprocessorOptions: {
        scss: {
          silenceDeprecations: ['legacy-js-api', 'import', 'global-builtin', 'color-functions'],
        },
      },
    },
    build: {
      write: false,
      minify: false,
      assetsInlineLimit: 10000000,
      cssCodeSplit: false,
      rollupOptions: { input: 'fixture', output: { format: 'iife', inlineDynamicImports: true } },
    },
  })
  const js = out.output.find((x) => x.type === 'chunk').code
  const css = out.output.find((x) => x.fileName.endsWith('.css')).source
  return { js, css }
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { js, css } = await compile()
  const files = {
    '/': [
      'text/html',
      '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Kline · Offline chat fixture</title><link rel="stylesheet" href="/ui.css"></head><body><div id="app"></div><script src="/ui.js"></script></body></html>',
    ],
    '/ui.js': ['text/javascript', js],
    '/ui.css': ['text/css', css],
  }
  const srv = createServer((req, res) => {
    const f = Object.hasOwn(files, req.url.split('?')[0]) ? files[req.url.split('?')[0]] : null
    if (!f || req.method !== 'GET') {
      res.writeHead(404)
      res.end()
      return
    }
    res.writeHead(200, {
      'Content-Type': f[0] + '; charset=utf-8',
      'Content-Security-Policy':
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src data:; img-src data: blob:; connect-src 'none'",
      'Cache-Control': 'no-store',
    })
    res.end(f[1])
  })
  srv.listen(0, '127.0.0.1', () =>
    console.log('Preview: http://127.0.0.1:' + srv.address().port + '/?mode=pc'),
  )
  setTimeout(() => srv.close(), 20 * 60 * 1000).unref()
}
