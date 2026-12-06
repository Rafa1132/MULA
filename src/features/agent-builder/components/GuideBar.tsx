"use client";

import { GUIDE, guideStep } from "../services/guide";
import { SECTORS } from "../services/sectors";
import type { Sector } from "../services/sectors";

type Props = {
  active: Sector;
  // How many problems each step has to fix, shown beside its name as in the structure's tabs.
  flags: Partial<Record<Sector, number>>;
  onStep: (sector: Sector) => void;
  onStructure: () => void;
};

/**
 * The guided view's header: the steps in order, what the current one asks for, and Back and Next. Skip
 * to the structure opens every sector in the tabs instead, at the same sector.
 */
export default function GuideBar({ active, flags, onStep, onStructure }: Props) {
  const index = SECTORS.findIndex((sector) => sector.id === active);
  const first = index === 0;
  const last = index === SECTORS.length - 1;
  const current = GUIDE[active];

  return <div className="guide-bar" role="region" aria-label="Guided steps">
    <ol className="guide-steps">
      {SECTORS.map((sector, number) => {
        const count = flags[sector.id] ?? 0;
        const isActive = sector.id === active;
        // Screen readers announce the current step from aria-current; other steps leave it out.
        let ariaCurrent: "step" | undefined;
        if (isActive) ariaCurrent = "step";
        return <li key={sector.id}>
          <button type="button" className="guide-step" aria-current={ariaCurrent} onClick={() => onStep(sector.id)}>
            <span className="guide-number">{number + 1}</span>
            {GUIDE[sector.id].title}
            {count > 0 && <span className="config-nav-flag" title={`${count} to fix`}>{count}</span>}
          </button>
        </li>;
      })}
    </ol>
    <div className="guide-body">
      <p className="guide-hint"><strong>Step {index + 1} of {SECTORS.length}: {current.title}.</strong> {current.hint}</p>
      <div className="guide-actions">
        <button type="button" className="text-button" onClick={onStructure}>Skip to the structure</button>
        {!first && <button type="button" className="guide-nav" onClick={() => onStep(guideStep(active, -1))}>Back</button>}
        {!last && <button type="button" className="guide-nav" onClick={() => onStep(guideStep(active, 1))}>Next</button>}
      </div>
    </div>
  </div>;
}
