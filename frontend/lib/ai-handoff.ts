import type { ResearchLabel, ResearchReference } from "@/lib/api/ai";

type Handoff = {
  scope: string;
  context: ResearchReference;
  label: ResearchLabel;
  question: string;
  from: string;
};

let pending: Handoff | null = null;

export function setAiHandoff(handoff: Handoff) {
  pending = handoff;
}

export function clearAiHandoff() {
  pending = null;
}

export function readAiHandoff(scope: string | null | undefined) {
  return pending?.scope === scope ? pending : null;
}
