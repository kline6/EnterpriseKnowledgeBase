export default {
  title: 'Role Management',
  internalRole: 'System built-in roles',
  customRole: 'Custom roles',
  systemAdmin: 'System admin',
  workspaceAdmin: 'Workspace admin',
  user: 'Regular user',
  roleName: 'Role name',
  inheritingRole: 'Inherited role',
  delete: {
    confirmTitle: 'Confirm to delete role:',
    confirmMessage: 'After deletion, all members under this role will be removed. Please proceed with caution.',
  },
  permission: {
    fixed: 'Built-in permissions are fixed. Select Members to see who has this role.',
    localScope: 'Assigned regular users can read the selected system directories, including members and contact information. This does not grant editing, resource or cross-workspace access.',
    legacy: 'Legacy settings are retained for reference only. Create a new role, review its permissions and assign members again.',
    read: 'View',
    title: 'Permission configuration',
    operationTarget: 'Operation target',
    moduleName: 'Module name'
  },
  member: {
    title: 'Members',
    add: 'Add Member',
    workspace: 'workspace',
    role: 'role',
    delete: {
      button: 'remove',
      confirmTitle: 'Whether to remove the member:',
  }
}
}
