"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import type { OrderDetail, Supplier } from "@/lib/types-procurement";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
/** Desatinné číslo ako reťazec (slovenská čiarka aj medzery), aby sa suma nestratila vo float. */
function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0%]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
}
function version(fd: FormData): number {
  return Number(fd.get("version"));
}
async function run(call: () => Promise<unknown>, message: string): Promise<FormState> {
  try {
    await call();
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/", "layout");
  return { ok: true, message };
}

function supplierBody(fd: FormData) {
  return {
    kind: text(fd, "kind") ?? "supplier", name: text(fd, "name") ?? "", ico: text(fd, "ico"), dic: text(fd, "dic"),
    ic_dph: text(fd, "ic_dph")?.toUpperCase() ?? null, address: text(fd, "address"), contact_person: text(fd, "contact_person"),
    email: text(fd, "email"), phone: text(fd, "phone"), iban: text(fd, "iban"), trades: text(fd, "trades"), note: text(fd, "note"),
  };
}

export async function createSupplier(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let s: Supplier;
  try {
    s = await api<Supplier>(`/organizations/${id(fd, "org_id")}/suppliers`, { method: "POST", body: supplierBody(fd) });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/suppliers/${s.id}`);
}

export async function updateSupplier(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/suppliers/${id(fd, "supplier_id")}`, { method: "PATCH", body: { ...supplierBody(fd), version: version(fd) } }),
    "Údaje dodávateľa boli uložené.");
}

export async function setSupplierActive(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const active = fd.get("is_active") === "true";
  return run(() => api(`/suppliers/${id(fd, "supplier_id")}`, { method: "PATCH", body: { is_active: active, version: version(fd) } }),
    active ? "Dodávateľ bol znova aktivovaný." : "Dodávateľ bol deaktivovaný.");
}

export async function evaluateSupplier(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const project = text(fd, "project_id");
  return run(() => api(`/suppliers/${id(fd, "supplier_id")}/evaluations`, {
    method: "POST",
    body: {
      project_id: project ? id(fd, "project_id") : null, price_score: Number(fd.get("price_score")),
      quality_score: Number(fd.get("quality_score")), deadline_score: Number(fd.get("deadline_score")),
      communication_score: Number(fd.get("communication_score")), comment: text(fd, "comment"),
    },
  }), "Hodnotenie bolo uložené.");
}

export async function saveProcurementSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/organizations/${id(fd, "org_id")}/procurement/settings`, {
    method: "PUT", body: { approval_limit: num(fd, "approval_limit"), allow_self_approval: fd.get("allow_self_approval") === "on" },
  }), "Nastavenia schvaľovania boli uložené.");
}

export async function createOrder(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let o: OrderDetail;
  try {
    o = await api<OrderDetail>(`/projects/${id(fd, "project_id")}/purchase-orders`, {
      method: "POST",
      body: {
        supplier_id: id(fd, "supplier_id"), title: text(fd, "title") ?? "", delivery_date: text(fd, "delivery_date"),
        delivery_address: text(fd, "delivery_address"), note: text(fd, "note"),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/orders/${o.id}`);
}

export async function updateOrder(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/purchase-orders/${id(fd, "order_id")}`, {
    method: "PATCH",
    body: {
      supplier_id: id(fd, "supplier_id"), title: text(fd, "title") ?? "", delivery_date: text(fd, "delivery_date"),
      delivery_address: text(fd, "delivery_address"), note: text(fd, "note"), version: version(fd),
    },
  }), "Objednávka bola uložená.");
}

export async function deleteOrder(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projectId = id(fd, "project_id");
  try {
    await api(`/purchase-orders/${id(fd, "order_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/projects/${projectId}/orders`);
}

export async function addOrderLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const material = text(fd, "material_id");
  return run(() => api(`/purchase-orders/${id(fd, "order_id")}/lines`, {
    method: "POST",
    body: {
      material_id: material ? id(fd, "material_id") : null, description: text(fd, "description") ?? "", unit: text(fd, "unit") ?? "ks",
      quantity: num(fd, "quantity") ?? "", unit_price: num(fd, "unit_price") ?? "", vat_rate: num(fd, "vat_rate") ?? "23",
      budget_code: text(fd, "budget_code"),
    },
  }), "Položka bola pridaná.");
}

export async function deleteOrderLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/purchase-order-lines/${id(fd, "line_id")}`, { method: "DELETE" }), "Položka bola odstránená.");
}

export async function orderStep(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const step = String(fd.get("step"));
  const orderId = id(fd, "order_id");
  const v = version(fd);
  const messages: Record<string, string> = {
    submit: "Objednávka bola odoslaná na schválenie.", approve: "Objednávka bola schválená.", reject: "Objednávka bola vrátená na prepracovanie.",
    cancel: "Objednávka bola stornovaná.", close: "Objednávka bola uzavretá.",
  };
  if (!(step in messages)) return { ok: false, message: "Neznámy krok." };
  const call = () => {
    switch (step) {
      case "submit": return api(`/purchase-orders/${orderId}/submit`, { method: "POST", body: { version: v } });
      case "approve": return api(`/purchase-orders/${orderId}/decide`, { method: "POST", body: { approve: true, version: v } });
      case "reject": return api(`/purchase-orders/${orderId}/decide`, { method: "POST", body: { approve: false, reason: text(fd, "reason"), version: v } });
      case "cancel": return api(`/purchase-orders/${orderId}/cancel`, { method: "POST", body: { reason: text(fd, "reason") ?? "", version: v } });
      default: return api(`/purchase-orders/${orderId}/close`, { method: "POST", body: { version: v } });
    }
  };
  return run(call, messages[step]);
}

export async function receiveOrder(_: FormState | undefined, fd: FormData): Promise<FormState> {
  // Riadky formulára: qty_<line_id>; prázdne a nulové sa preskočia.
  const lines = [...fd.keys()].filter((k) => k.startsWith("qty_")).map((k) => ({ line_id: k.slice(4), quantity: num(fd, k) }))
    .filter((l) => UUID.test(l.line_id) && l.quantity !== null && Number(l.quantity) !== 0);
  if (lines.length === 0) return { ok: false, message: "Zadajte prijaté množstvo aspoň pri jednej položke." };
  const wh = text(fd, "warehouse_id");
  return run(() => api(`/purchase-orders/${id(fd, "order_id")}/receive`, {
    method: "POST",
    body: {
      received_on: text(fd, "received_on"), delivery_note: text(fd, "delivery_note"), note: text(fd, "note"),
      warehouse_id: wh ? id(fd, "warehouse_id") : null, lines,
    },
  }), "Dodávka bola prijatá.");
}
