export type BriefItem = { title: string; detail: string | null; link: string; due: string | null; amount: string | null; currency: string | null };
export type BriefSection = { key: "late" | "unpaid" | "approve"; label: string; count: number; items: BriefItem[] };
export type BriefText = { text: string; conversation_id: string; provider: string; created_at: string };
export type Briefing = { day: string; sections: BriefSection[]; ai_ready: boolean; can_set_ai: boolean; text: BriefText | null };
