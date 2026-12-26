import { AiWorkspace } from "@/components/ai-workspace";
import { z } from "zod";

export default async function AiPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const conversation = z.uuid().safeParse(params.conversation);
  const response = z.uuid().safeParse(params.response);
  return (
    <AiWorkspace
      initialConversation={conversation.data}
      initialResponse={conversation.success ? response.data : undefined}
    />
  );
}
