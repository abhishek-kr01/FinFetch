import type {
  Attachment,
  ResearchLabel,
  ResearchReference,
} from "@/lib/api/ai";

type Handoff = {
  scope: string;
  context: ResearchReference;
  label: ResearchLabel;
  question: string;
  from: string;
};

let pending: Handoff | null = null;
let pendingFile: { scope: string; file: Attachment } | null = null;

export function setAiHandoff(handoff: Handoff) {
  pending = handoff;
  pendingFile = null;
}

export function clearAiHandoff() {
  pending = null;
  pendingFile = null;
}

export function readAiHandoff(scope: string | null | undefined) {
  return pending?.scope === scope ? pending : null;
}

export function setAiFileHandoff(scope: string, file: Attachment) {
  pending = null;
  pendingFile = { scope, file };
}

export function readAiFileHandoff(scope: string | null | undefined) {
  return pendingFile && pendingFile.scope === scope ? pendingFile.file : null;
}

export function clearAiFileHandoff() {
  pendingFile = null;
}
