import type { Metadata } from "next";
import { DiaryApp } from "./diary-app";

export const metadata: Metadata = { title: "Zápis do denníka" };
// Stránka neobsahuje žiadne údaje firmy, preto sa smie uložiť v telefóne na prácu bez signálu.
export const dynamic = "force-static";

export default function OfflineDiaryPage() {
  return <DiaryApp />;
}
