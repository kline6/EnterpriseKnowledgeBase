export default {
  title: '角色管理',
  internalRole: '系統內置角色',
  customRole: '自定義角色',
  systemAdmin: '系統管理員',
  workspaceAdmin: '工作空間管理員',
  user: '普通用戶',
  roleName: '角色名稱',
  inheritingRole: '繼承角色',
  delete: {
    confirmTitle: '是否刪除角色：',
    confirmMessage: '刪除後，該角色下的成員都會被移除，請謹慎操作。',
  },
  permission: {
    fixed: '內置角色的權限由系統固定，可切換到「成員」查看名單。',
    localScope: '勾選後，所有已獲指派此角色的普通用戶都能唯讀查看相應系統目錄，包括成員及聯絡方式。不授予編輯、資源或跨工作空間權限。',
    legacy: '舊版角色僅保留歷史設定，不授予權限。請新增角色，確認所需權限後重新指派成員。',
    read: '查看',
    title: '權限配置',
    operationTarget: '操作對象',
    moduleName: '模塊名稱'
  },
  member: {
    title: '成員',
    add: '新增成員',
    workspace: '工作空間',
    role: '角色',
    delete: {
      button: '移除',
      confirmTitle: '是否移除成員：',
    },
  }
};