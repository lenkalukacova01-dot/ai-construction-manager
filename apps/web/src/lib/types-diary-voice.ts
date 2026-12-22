import type { Priority, Weather } from "./types-diary";

export type VoiceLanguage = "sk" | "uk";
export type VoiceInfo = {
  transcription: "server" | "browser"; ai: boolean; provider_label: string | null; languages: VoiceLanguage[]; max_seconds: number;
  can_create_tasks: boolean;
};
export type VoiceTarget = { mode: "create" | "append" | "addendum"; entry_id: string | null; version: number | null; workers_count: number | null };
export type VoiceProposal = {
  ai: boolean; message: string | null; warnings: string[]; work_description: string | null; workers_count: number | null;
  weather: Weather | null; temperature_min: string | null; temperature_max: string | null; materials: string | null;
  machinery: string | null; inspections: string | null; events: string | null;
  tasks: { title: string; due_date: string | null; priority: Priority }[];
  material_requests: { name: string; quantity: string | null; unit: string | null; needed_on: string | null }[];
};
export type VoiceSave = {
  entry_date: string; mode: VoiceTarget["mode"]; version: number | null; work_description: string | null; workers_count: number | null;
  weather: string | null; temperature_min: string | null; temperature_max: string | null; materials: string | null;
  machinery: string | null; inspections: string | null; events: string | null;
  tasks: { title: string; due_date: string | null; priority: string; assignee_id: string | null }[];
  material_requests: { name: string; quantity: string | null; unit: string | null; needed_on: string | null; assignee_id: string | null }[];
};
