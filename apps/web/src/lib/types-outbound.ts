export type SendKind = "invoice" | "purchase_order" | "invitation" | "diary_share" | "change_order" | "quality_issue" | "project_report" | "timesheet" | "transfer" | "portal_link";
export type DocResponse = "confirmed" | "other_date" | "approved" | "rejected" | "done";
export type SendChannel = "email" | "sms" | "whatsapp" | "link";
export type Recipient = { name: string; email: string | null; phone: string | null };
export type Sent = {
  id: string; channel: SendChannel | "mailto" | "portal"; recipient: string | null; recipient_name: string | null; sent_by: string | null; created_at: string;
  email_status: string | null; opened: number; response: DocResponse | null; signed: boolean; response_date: string | null;
  response_name: string | null; response_note: string | null; responded_at: string | null;
};
export type SendOptions = {
  recipients: Recipient[]; subject: string; message: string; short_message: string; company_mail: boolean; can_save_contact: boolean; has_pdf: boolean; has_link: boolean; history: Sent[];
};
export type SendResult = { status: "queued" | "open"; to: string | null; text: string; link: string | null; url: string; qr: string | null };
export type Contact = {
  id: string; project_id: string | null; kind: string; name: string; company: string | null; email: string | null; phone: string | null; note: string | null; version: number;
};
export type Contacts = { items: Contact[]; can_manage: boolean };
export const CONTACT_KIND: Record<string, string> = {
  client: "Objednávateľ", investor: "Investor", supervisor: "Technický dozor", designer: "Projektant", safety: "Koordinátor BOZP",
  authority: "Úrad", accountant: "Účtovníctvo", other: "Iný kontakt",
};
export const CHANNEL_LABEL: Record<Sent["channel"], string> = { email: "e-mail", mailto: "e-mail z vlastnej pošty", sms: "SMS", whatsapp: "WhatsApp", link: "odkaz", portal: "portál" };
export type PublicDocument = {
  type: string; title: string; file_name: string; organization: string; expires_at: string; cancelled: boolean; delivery_date: string | null;
  can_respond: boolean; response: DocResponse | null; response_date: string | null; responded_at: string | null; response_name: string | null;
};
export type WaitingItem = { id: string; title: string; detail: string | null; link: string; amount: string | null; currency: string | null; due: string | null; since: string | null };
export type Waiting = { total: number; groups: { key: string; label: string; count: number; items: WaitingItem[] }[] };
