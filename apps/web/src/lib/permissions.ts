import type { Membership } from "./types";

export function can(m: Membership, permission: string): boolean {
  return m.permissions.includes(permission);
}
export function canAny(m: Membership, ...permissions: string[]): boolean {
  return permissions.some((p) => m.permissions.includes(p));
}
