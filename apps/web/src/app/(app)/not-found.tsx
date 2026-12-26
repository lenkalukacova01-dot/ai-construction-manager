import { ButtonLink, Card, EmptyState } from "@/components/ui";

export default function NotFound() {
  return <Card><EmptyState title="Stránku sme nenašli" text="Záznam bol zmazaný alebo k nemu nemáte prístup." action={<ButtonLink href="/dashboard">Späť na dashboard</ButtonLink>} /></Card>;
}
