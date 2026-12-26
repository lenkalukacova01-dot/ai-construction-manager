export const LOGO_ANIMATIONS = ["zoom-out", "bounce", "none"] as const;
export type LogoAnimation = (typeof LOGO_ANIMATIONS)[number];
export const LOGO_CLASS: Record<LogoAnimation, string> = { "zoom-out": "logo-zoom-out", bounce: "logo-bounce", none: "" };

export type Membership = { organization_id: string; organization_name: string; logo_path?: string | null; logo_animation?: LogoAnimation; roles: string[]; permissions: string[]; mfa_blocked?: boolean };
export type Me = { id: string; email: string; full_name: string; memberships: Membership[] };

export type Organization = {
  id: string; name: string; ico: string; dic: string | null; ic_dph: string | null; street: string | null;
  city: string | null; postal_code: string | null; country: string; contact_person: string | null; email: string | null;
  phone: string | null; logo_path: string | null; bank_iban: string | null; bank_swift: string | null;
  version: number; created_at: string; updated_at: string;
};

export const PROJECT_STATUSES = [
  "preparation", "offer", "approved", "contracted", "ready", "in_progress",
  "suspended", "handover", "completed", "warranty_claim", "archived",
] as const;
export type ProjectStatus = (typeof PROJECT_STATUSES)[number];

export type Project = {
  id: string; organization_id: string; project_number: string; name: string; client_name: string | null;
  investor_name: string | null; site_address: string | null; building_type: string | null;
  contract_value: string | null; currency: string; start_date: string | null; end_date: string | null;
  project_manager_id: string | null; site_manager_id: string | null; foreman_id: string | null;
  status: ProjectStatus; description: string | null; version: number; created_at: string; updated_at: string;
};

export type Page<T> = { items: T[]; limit: number; offset: number };

export type Member = {
  membership_id: string; user_id: string; email: string | null; full_name: string | null;
  role_code: string; role_name: string; status: "active" | "suspended" | "removed"; version: number;
};
export type Role = { id: string; code: string; name: string; description: string; is_system: boolean };
export type Invitation = {
  id: string; email: string; role_id: string; project_ids: string[]; status: string; expires_at: string; created_at: string;
};
export type ProjectMember = {
  id: string; user_id: string; full_name: string | null; email: string | null; project_role: string;
  valid_from: string | null; valid_until: string | null;
};
export type AuditEntry = {
  id: number; table_schema: string; table_name: string; record_id: string | null; action: string;
  old_values: Record<string, unknown> | null; new_values: Record<string, unknown> | null;
  actor_user_id: string | null; request_id: string | null; created_at: string;
};
