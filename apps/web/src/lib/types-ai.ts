export type ProviderInfo = { code: string; label: string; configured: boolean; external: boolean; default_model: string | null; note: string };
export type AiSettings = {
  provider: string; provider_label: string; model: string | null; effective_model: string | null; enabled: boolean; allow_external: boolean;
  monthly_limit: number; user_hourly_limit: number; version: number; month_runs: number; can_manage: boolean; providers: ProviderInfo[];
};
export type AgentInfo = { code: string; name: string; description: string; tools: string[] };
export type Conversation = {
  id: string; agent: string; agent_name: string; project_id: string | null; project_number: string | null; title: string;
  created_at: string; updated_at: string;
};
export type AiMessage = {
  id: string; role: "user" | "assistant"; content: string; sources: { tool: string; label: string }[];
  provider: string | null; model: string | null; created_at: string;
};
export type ConversationDetail = Conversation & { messages: AiMessage[] };
export type AiRun = {
  id: string; user_name: string | null; agent: string; provider: string; model: string | null; tools: string[]; status: string;
  error: string | null; prompt_tokens: number | null; completion_tokens: number | null; duration_ms: number | null; created_at: string;
};
