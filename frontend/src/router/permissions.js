export function canAccessRoute(meta, role) {
  return (!meta.requiresAdmin || role === 'admin') && (!meta.roles || meta.roles.includes(role))
}
