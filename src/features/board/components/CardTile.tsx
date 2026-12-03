"use client";

import type { Card } from "../types";
import { assigneeLabel } from "../services/columns";

/** One card in a column. The whole tile is a button that opens the card's panel. */
export default function CardTile({ card, onOpen }: { card: Card; onOpen: (card: Card) => void }) {
  return <li>
    <button type="button" className="board-card" data-state={card.column} onClick={() => onOpen(card)}>
      <span className="board-card-title">{card.title}</span>
      <span className="board-card-status">{assigneeLabel(card.assignee)}</span>
      {card.column === "todo" && card.notes && <span className="board-card-notes">{card.notes}</span>}
    </button>
  </li>;
}
