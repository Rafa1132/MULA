import assert from "node:assert/strict";
import test from "node:test";
import { artworkFor } from "../services/agent-art.ts";
import { CATALOGUE_ENTRIES } from "../../catalogue/data.ts";

const entries = [
  { type: "agent", agentTemplate: "video-editor", image: "/catalogue/video-editor.png", imageAlt: "Portrait of the Video editor agent" },
  { type: "agent", image: "/catalogue/operator.png", imageAlt: "Operator" },
  { type: "app", agentTemplate: "stock-sheet", image: "/catalogue/stock-sheet.png", imageAlt: "Stock sheet" },
];

test("an agent added from the Catalogue gets that entry's artwork", () => {
  assert.deepEqual(artworkFor("video-editor", entries), { src: "/catalogue/video-editor.png", alt: "Portrait of the Video editor agent" });
});

test("an agent the Catalogue doesn't ship has no artwork, so the card shows its initial", () => {
  assert.deepEqual(artworkFor("my-own-agent", entries), { src: "", alt: "" });
  // An entry without a template never matches, even by its id.
  assert.deepEqual(artworkFor("operator", entries), { src: "", alt: "" });
});

test("only agents match, never an app with the same name", () => {
  assert.deepEqual(artworkFor("stock-sheet", entries), { src: "", alt: "" });
});

test("every agent the Catalogue ships has artwork for its saved card", () => {
  for (const entry of CATALOGUE_ENTRIES.filter((candidate) => candidate.agentTemplate)) {
    assert.notEqual(artworkFor(entry.agentTemplate, CATALOGUE_ENTRIES).src, "", entry.id);
  }
});
