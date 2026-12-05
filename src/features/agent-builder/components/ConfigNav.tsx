"use client";

import { useRef } from "react";
import type { KeyboardEvent } from "react";
import { SECTORS, nextSector } from "../services/sectors";
import type { Sector } from "../services/sectors";

type Props = {
  active: Sector;
  // How many problems each sector has to fix, shown beside its name so a hidden one isn't missed.
  flags: Partial<Record<Sector, number>>;
  onSelect: (sector: Sector) => void;
};

/** The header over the configuration: one tab per sector. ← → move between them, as in any tab list. */
export default function ConfigNav({ active, flags, onSelect }: Props) {
  const list = useRef<HTMLDivElement>(null);

  function keyDown(event: KeyboardEvent<HTMLDivElement>) {
    let step: 1 | -1 | 0 = 0;
    if (event.key === "ArrowRight") step = 1;
    if (event.key === "ArrowLeft") step = -1;
    if (step === 0) return;
    event.preventDefault();
    const next = nextSector(active, step);
    onSelect(next);
    list.current?.querySelector<HTMLButtonElement>(`#${tabId(next)}`)?.focus();
  }

  return <div className="config-nav" role="tablist" aria-label="Configuration" ref={list} onKeyDown={keyDown}>
    {SECTORS.map((sector) => {
      const selected = sector.id === active;
      const count = flags[sector.id] ?? 0;
      let tabIndex = -1;
      if (selected) tabIndex = 0;
      return <button key={sector.id} type="button" role="tab" id={tabId(sector.id)} aria-selected={selected}
        aria-controls={panelId(sector.id)} tabIndex={tabIndex} className="config-nav-tab" onClick={() => onSelect(sector.id)}>
        {sector.label}
        {sector.tag && <span className="config-nav-tag">{sector.tag}</span>}
        {count > 0 && <span className="config-nav-flag" title={`${count} to fix`}>{count}</span>}
      </button>;
    })}
  </div>;
}

export function tabId(sector: Sector) {
  return `config-tab-${sector}`;
}

export function panelId(sector: Sector) {
  return `config-panel-${sector}`;
}
