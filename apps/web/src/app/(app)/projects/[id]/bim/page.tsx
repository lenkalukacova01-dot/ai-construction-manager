import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import type { BimModel } from "@/lib/types-bim";
import { ButtonLink, Card, EmptyState } from "@/components/ui";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "BIM model" };

export default async function BimModelsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("document.read")) notFound();
  const models = await api<BimModel[]>(`/projects/${id}/bim-models`);
  return (
    <Card title="BIM modely (IFC)" actions={<ButtonLink variant="secondary" href={`/projects/${id}/documents`}>Nahrať IFC do dokumentácie</ButtonLink>}>
      {models.length === 0 ? (
        <EmptyState title="Zatiaľ žiadny spracovaný model"
          text="Nahrajte IFC súbor (.ifc) do dokumentácie stavby a v detaile dokumentu kliknite na „Spracovať BIM model“. Aplikácia prečíta prvky, podlažia, materiály a množstvá uložené v modeli." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {models.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <div>
                <Link href={`/projects/${id}/bim/${m.id}`} className="font-medium text-accent-700 hover:underline">{m.document_title} · verzia {m.version_no}</Link>
                <p className="text-xs text-slate-500">
                  {m.file_name} · {m.ifc_schema} · {formatNumber(m.element_count, 0)} prvkov · {formatNumber(m.link_count, 0)} prepojení · {m.created_by_name ?? "používateľ"} · {formatDateTime(m.created_at)}
                </p>
              </div>
              <span className="flex gap-2">
                <ButtonLink variant="secondary" href={`/projects/${id}/bim/${m.id}/3d`}>3D</ButtonLink>
                <ButtonLink variant="secondary" href={`/projects/${id}/bim/${m.id}`}>Prvky a výkaz</ButtonLink>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
