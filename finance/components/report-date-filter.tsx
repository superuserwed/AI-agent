"use client";
import { useEffect, useRef, useState } from "react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";

function dayKey(date: Date) {
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
}

export function ReportDateFilter({ from, until, latest, count, onChange }: {
  from: string; until: string; latest?: string; count: number;
  onChange: (from: string, until: string) => void;
}) {
  const [editing, setEditing] = useState<"from" | "until" | null>(null);
  const [month, setMonth] = useState(new Date());
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!editing) return;
    const closeOutside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setEditing(null);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [editing]);
  const year = month.getFullYear(), index = month.getMonth();
  const first = (new Date(year, index, 1).getDay() + 6) % 7;
  const days = new Date(year, index + 1, 0).getDate();
  function close() { setEditing(null); trigger.current?.focus(); }
  return <div className="date-filter" ref={root} onKeyDown={e => { if (editing && e.key === "Escape") close(); }}
    onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setEditing(null); }}>
    <button className="range-trigger" ref={trigger} aria-expanded={!!editing} onClick={() => {
      if (editing) return close();
      const start = from || until || latest;
      setMonth(start ? new Date(start + "T12:00:00") : new Date());
      setEditing("from");
    }}><CalendarDays size={16} />{from || until ? [from || "不限", until || "不限"].join(" — ") : "发布日期"}<ChevronDown size={14} /></button>
    {(from || until) && <button onClick={() => { onChange("", ""); close(); }}>重置</button>}
    <span aria-live="polite">{count} 份材料</span>
    {editing && <div className="range-panel" role="group" aria-label="筛选发布日期">
      <div className="range-fields">{(["from", "until"] as const).map(key =>
        <button key={key} aria-pressed={editing === key} onClick={() => setEditing(key)}>
          <small>{key === "from" ? "开始日期" : "结束日期"}</small>{(key === "from" ? from : until) || "不限"}
        </button>)}</div>
      <div className="range-month">
        <button aria-label="上个月" onClick={() => setMonth(new Date(year,index-1,1))}><ChevronLeft size={16}/></button>
        <strong>{year} 年 {index+1} 月</strong>
        <button aria-label="下个月" onClick={() => setMonth(new Date(year,index+1,1))}><ChevronRight size={16}/></button>
      </div>
      <div className="range-days">
        {Array.from("一二三四五六日", d => <small key={d}>{d}</small>)}
        {Array.from({length:first}, (_,i) => <span key={"space"+i} />)}
        {Array.from({length:days}, (_,i) => {
          const key = dayKey(new Date(year,index,i+1));
          return <button key={key} aria-label={key} aria-pressed={key === from || key === until}
            data-between={!!from && key > from && key < until} disabled={editing === "until" && !!from && key < from}
            onClick={() => {
              if (editing === "from") { onChange(key, until >= key ? until : ""); setEditing("until"); }
              else { onChange(from,key); close(); }
            }}>{i+1}</button>;
        })}
      </div>
    </div>}
  </div>;
}
