/** Malé úložisko v zariadení (IndexedDB): `kv` drží posledný stav, `queue` zápisy čakajúce na odoslanie. */
export function openStore(name: string) {
  let opened: Promise<IDBDatabase> | null = null;
  const db = () => (opened ??= new Promise((resolve, reject) => {
    const r = indexedDB.open(name, 1);
    r.onupgradeneeded = () => { r.result.createObjectStore("kv"); r.result.createObjectStore("queue", { keyPath: "id" }); };
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => { opened = null; reject(r.error); };
  }));
  return async function tx<T>(store: "kv" | "queue", mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
    const d = await db();
    return new Promise((resolve, reject) => {
      const t = d.transaction(store, mode);
      const r = run(t.objectStore(store));
      t.oncomplete = () => resolve(r.result);        // zápis je istý až po dokončení transakcie
      t.onerror = t.onabort = () => reject(t.error);
    });
  };
}
