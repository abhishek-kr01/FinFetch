"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Feedback, useAction } from "@/components/account/controls";
import { useAccount } from "@/components/account/provider";
import { signInFor } from "@/lib/account-navigation";
import {
  readAiStatus,
  resolveResearchContext,
  type ResearchReference,
} from "@/lib/api/ai";
import { setAiHandoff } from "@/lib/ai-handoff";

export function AskAi({
  context,
  question,
  from,
  showUnavailable = false,
}: {
  context: ResearchReference;
  question: string;
  from: string;
  showUnavailable?: boolean;
}) {
  const auth = useAccount(true);
  const scope = auth.data?.session_scope;
  const csrf = auth.data?.csrf;
  const verified = auth.data?.account?.verified;
  const router = useRouter();
  const action = useAction();
  const status = useQuery({
    queryKey: ["account", "ai", scope, "status"],
    queryFn: ({ signal }) => readAiStatus(signal),
    enabled: Boolean(scope && verified),
    staleTime: 15_000,
    gcTime: 0,
    // Share the query with the workspace. Never use the generic public capability
    // response to authorize account-bound fixture actions.
  });
  if (!auth.data?.fixtures) return null;
  if (!verified)
    return (
      <Link
        className="control"
        data-variant="quiet"
        href={auth.data.account ? "/account/verify" : signInFor("/ai")}
      >
        Ask AI
      </Link>
    );
  const calculator = ["compound", "cagr", "sip", "return"].includes(
    context.kind,
  );
  if (
    status.data?.mode !== "fixture" ||
    (!calculator && !status.data.research_tools)
  ) {
    return showUnavailable && status.isSuccess ? (
      <span className="secondary-text text-sm">Ask AI unavailable</span>
    ) : null;
  }
  return (
    <div className="max-w-full space-y-2">
      <button
        className="control"
        data-variant="quiet"
        type="button"
        disabled={action.busy}
        onClick={() =>
          void action.run(async () => {
            if (!scope || !csrf) return;
            const label = await resolveResearchContext(csrf, context);
            setAiHandoff({ scope, context, label, question, from });
            router.push("/ai");
          })
        }
      >
        <span aria-hidden="true">✧</span>
        {action.busy ? "Checking context…" : "Ask AI"}
      </button>
      <Feedback error>{action.error}</Feedback>
    </div>
  );
}
