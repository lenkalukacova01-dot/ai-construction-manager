const block = "animate-pulse rounded-xl bg-slate-200/70";
export default function Loading() {
  return (
    <div role="status" aria-label="Načítavam dashboard" className="flex flex-col gap-5">
      <div className={`${block} h-9 w-56`} />
      <div className="grid gap-5 xl:grid-cols-3"><div className={`${block} h-80 xl:col-span-2`} /><div className="grid grid-cols-2 gap-3 lg:grid-cols-4 xl:grid-cols-2">{[0, 1, 2, 3].map((i) => <div key={i} className={`${block} min-h-28`} />)}</div></div>
      <div className="grid gap-5 lg:grid-cols-2"><div className={`${block} h-72`} /><div className={`${block} h-72`} /></div>
    </div>
  );
}
