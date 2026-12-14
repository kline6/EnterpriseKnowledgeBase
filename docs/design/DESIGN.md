# Kline UI 设计规范

> 本文件记录 Kline 前端的设计来源、令牌体系与落地方式。Kline 是基于上游社区版的独立分支，来源与许可见 [NOTICE](../../NOTICE) 和 [LICENSE](../../LICENSE)。界面层已整体重做，仅保留 Element Plus 的组件 API 契约。

![总览](shell-home.png)

![登录页](login.png)

---

## 1. 设计参考（GitHub 开源项目）

| 项目 | 借鉴点 | 落地位置 |
| --- | --- | --- |
| [Dify](https://github.com/langgenius/dify) · `packages/dify-ui`（[README](https://github.com/langgenius/dify/blob/40df83de/packages/dify-ui/README.md)） | 单一语义令牌出口 + `cva` 变体式组件；Tailwind/CSS-first 的皮肤层与业务组件解耦 | `ui/src/styles/kline-design.scss` 的 token 层（`--kline-*`）+ 只覆盖 Element Plus 语义选择器，不碰业务组件 |
| [Lobe UI](https://github.com/lobehub/lobe-ui)（[token engine PR](https://github.com/lobehub/lobe-ui/pull/695)） | 品牌变量前缀化（`--lobe-*`）、令牌键名沿用组件库命名，避免使用者代码改动 | `--kline-brand*` 只做「品牌表达」，其余继续用 `--el-*`，组件零改动 |
| [Cherry Studio](https://github.com/CherryHQ/cherry-studio)（[基础色系重构 PR](https://github.com/CherryHQ/cherry-studio/pull/15994)、[自定义 CSS 文档](https://docs.cherry-ai.com/pre-basic/personalization-settings/custom-css)） | 分层中性色（background / soft / mute）、主题色不得泄漏到 input 边框与 focus ring | input/select 边框固定 `--kline-border-strong`，focus ring 仅用 `rgba(59,130,246,.12)` 三层描边 |
| [Open WebUI](https://github.com/open-webui/open-webui)（[侧栏布局 PR](https://github.com/open-webui/open-webui/pull/28501)） | 固定宽侧栏 + 独立滚动区、折叠态不挤压内容列 | `--app-layout-left-width: 244px`，内容区 `min-height` + 自身滚动 |

通用设计约束：
- **一个强调色**：品牌渐变 `#3B82F6 → #7C3AED`。除主按钮、激活态、品牌标识外不使用第二种彩色。
- **中性优先**：页面底色 `#F6F7F9`，卡片纯白，靠 1px 描边 + 轻阴影分层，不用重投影。
- **半径阶梯**：4 / 8 / 10 / 14 / 18 / 24 / pill，同层级元素半径一致。
- **动效**：`140ms` 微交互、`220ms` 面板展开，缓动 `cubic-bezier(.4,0,.2,1)`。

---

## 2. 令牌

定义在 `ui/src/styles/kline-design.scss` 的 `:root`，可整体替换换肤：

```css
--kline-brand: #3b82f6;
--kline-brand-2: #7c3aed;
--kline-brand-gradient: linear-gradient(135deg, #3b82f6 0%, #7c3aed 100%);
--kline-brand-soft: rgba(59, 130, 246, 0.1);

--kline-surface-0: #ffffff;
--kline-surface-1: #f8fafc;
--kline-surface-2: #f2f4f7;

--kline-border: #e8ebf0;
--kline-border-strong: #d7dde6;

--kline-text-1: #101828;   /* 标题 */
--kline-text-2: #475467;   /* 正文 */
--kline-text-3: #98a2b3;   /* 辅助 */

--kline-radius-xs: 6px;   --kline-radius-sm: 8px;
--kline-radius-md: 10px;  --kline-radius-lg: 14px;
--kline-radius-xl: 18px;  --kline-radius-2xl: 24px;
--kline-radius-pill: 999px;

--kline-shadow-xs: 0 1px 2px rgba(16, 24, 40, 0.04);
--kline-shadow-sm: 0 1px 3px rgba(16, 24, 40, 0.06);
--kline-shadow-md: 0 12px 28px -12px rgba(16, 24, 40, 0.18), 0 2px 6px rgba(16, 24, 40, 0.04);
--kline-shadow-lg: 0 28px 56px -20px rgba(16, 24, 40, 0.24), 0 4px 12px rgba(16, 24, 40, 0.06);
--kline-shadow-glow: 0 8px 20px -8px rgba(59, 130, 246, 0.55);

--kline-ease: cubic-bezier(0.4, 0, 0.2, 1);
```

Element Plus 主题色在 `ui/src/styles/element-plus.scss` 与 `ui/src/stores/modules/theme.ts`（默认 `#3B82F6`）双处对齐；`ui/src/utils/theme.ts` 的 `themeList` 提供 default / orange / green / purple / red 五套预置，登录页背景图随主题切换 `ui/public/theme/*.jpg`。

---

## 3. 组件规范

| 组件 | 规范 |
| --- | --- |
| 主按钮 | 品牌渐变 + `--kline-shadow-glow`，hover 提亮 4%，active 去光晕；`is-text / is-link / is-plain` 不参与渐变 |
| 次按钮 | 白底 + `--kline-border` 描边，hover 底色 `--kline-surface-1` |
| 输入 / 选择 | 10px 圆角，常态 1px `--kline-border-strong`，focus 三层 ring（1px 主色 + 12%/6% 外扩） |
| 卡片 | 14px 圆角、`--kline-shadow-sm`、无顶部重描边 |
| 表格 | 表头 `--kline-surface-1` + 13px 次级文字，隐藏 EP 自带内层底线，行 hover 底色 `--kline-surface-1` |
| 弹窗 / 抽屉 | 20px 圆角、`--kline-shadow-lg`、头部/底部分隔线，抽屉仅左侧圆角 |
| 标签 | pill 半径，primary/success/warning/danger 用 10% 透明底 + 实色字 |
| 侧栏菜单 | 40px 条目、10px 圆角，激活态 10% 品牌淡底 + 左侧 3px 渐变指示条 |
| 顶栏 | 60px、`rgba(255,255,255,.82)` + `backdrop-filter: saturate(1.8) blur(14px)`、1px 底边 |
| 登录页 | 33/66 分栏；左侧品牌图 24px 圆角 + 品牌遮罩；右侧 440px 毛玻璃卡片；背景 mesh 双 radial 光斑 |

---

## 4. 品牌资产

| 资产 | 文件 |
| --- | --- |
| 渐变 Logo（mark + 字标） | `ui/src/assets/logo/kline-logo.svg` |
| 单色 Logo（跟随文字色） | `ui/src/assets/logo/kline-logo-currentColor.svg` |
| 方形图标 | `ui/src/assets/logo/logo.svg`、`logo-currentColor.svg` |
| 光栅图标 | `ui/src/assets/logo/logo.png`（256×256） |
| favicon | `ui/public/favicon.ico`（16–256 多尺寸） |
| 主题背景 | `ui/public/theme/{default,orange,green,purple,red}.jpg` |
| 品牌名 / 标题 | Kline；由 `ui/env/.env`、`ui/env/.env.chat` 中的 `VITE_APP_TITLE` 配置 |

Logo 构图：28×28 渐变圆角方块（135° `#3B82F6 → #7C3AED`）+ 三根白色蜡烛实体（x = 8.5 / 16 / 23.5）+ 半透明影线（x = 11 / 18.5 / 26）；字标为 `stroke-width: 3.2`、`stroke-linecap: round` 的 `currentColor` 路径组，随文字色自动适配深色/浅色背景。

---

## 5. 页面结构（应用外壳）

```
.app-header                     固定 60px，毛玻璃 + 1px 底边
  .app-top-bar-container        左侧 Logo(Kline) / 中部胶囊导航 / 右侧用户区
.layout-container
  .layout-container__left       244px，白底 + 右描边，可折叠
    .sidebar .el-menu           40px 圆角条目，激活态渐变指示条
  .layout-container__main       独立滚动，padding 20px 24px 40px
    .home-hero                  品牌渐变淡底横幅 + 渐变文字标题 + slogan
    .el-card                    资源卡片 / 表格 / 统计
```

`ui/src/views/home/index.vue` 的 hero 标题取 `theme.themeInfo?.title || defaultSetting.title`，副标题取 `theme.themeInfo?.slogan`（缺省走 i18n `theme.defaultSlogan`），因此在系统设置里改品牌名不需要重新构建。

---

## 6. 改动落点

- 令牌 / 皮肤：`ui/src/styles/kline-design.scss`、`variables.scss`、`element-plus.scss`、`index.scss`（`@use` 必须排在所有 `@import` 之前）
- 主题默认值与预置：`ui/src/stores/modules/theme.ts`、`ui/src/utils/theme.ts`
- 品牌渲染：`ui/src/layout/component/LogoFull.vue`、`LogoIcon.vue`、`ui/admin.html`、`ui/chat.html`
- 登录/首页/定价/关于：`ui/src/views/login/**`、`ui/src/layout/**`、`ui/src/views/home/index.vue`、`ui/src/views/top-about/index.vue`
- 构建：`cd ui && npm run type-check && npm run build && npm run build-chat`

## 7. 验证方式

模型/CI 无图像输入时，用计算样式探针替代肉眼：headless Chrome + CDP（Node ≥ 22 原生 `WebSocket`）渲染 mock 页并读取 `getComputedStyle`，断言关键令牌与组件样式已生效；设计界面截图见本目录 `shell-home.png`、`login.png`。
