export default {
  title: '角色管理',
  internalRole: '系统内置角色',
  customRole: '自定义角色',
  systemAdmin: '系统管理员',
  workspaceAdmin: '工作空间管理员',
  user: '普通用户',
  roleName: '角色名称',
  inheritingRole: '继承角色',
  delete: {
    confirmTitle: '是否删除角色：',
    confirmMessage: '删除后，该角色下的成员都会被移除，请谨慎操作。',
  },
  permission: {
    fixed: '内置角色的权限由系统固定，可切换到“成员”查看名单。',
    localScope: '勾选后，所有已分配此角色的普通用户都能只读查看相应系统目录，包括成员及联系方式。不授予编辑、资源或跨工作空间权限。',
    legacy: '旧版角色仅保留历史配置，不授予权限。请新建角色，确认所需权限后重新分配成员。',
    read: '查看',
    title: '权限配置',
    operationTarget: '操作对象',
    moduleName: '模块名称'
  },
  member: {
    title: '成员',
    add: '添加成员',
    workspace: '工作空间',
    role: '角色',
    delete: {
      button: '移除',
      confirmTitle: '是否删除成员：',
    }
  }
}
