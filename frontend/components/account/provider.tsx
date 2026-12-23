"use client";

import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  readAccountContext,
  readAccountSessions,
  writeAccount,
  AccountError,
  type AccountContext,
  type AccountWrite,
  type WriteResult,
} from "@/lib/api/account";
import { signInFor } from "@/lib/account-navigation";
import { clearAiHandoff } from "@/lib/ai-handoff";

type State = {
  data: AccountContext | null;
  failed: boolean;
  refresh: () => Promise<void>;
  mutate: <Path extends AccountWrite>(
    path: Path,
    body?: object,
    method?: "POST" | "PATCH" | "DELETE",
  ) => Promise<WriteResult<Path>>;
};

const Context = createContext<State | null>(null);
const contextKey = ["account", "context"] as const;
const sessionsKey = ["account", "sessions"] as const;
const savedScreensKey = ["account", "saved-screens"] as const;
const savedComparisonsKey = ["account", "saved-comparisons"] as const;
const watchlistsKey = ["account", "watchlists"] as const;
const newsKey = ["account", "news"] as const;
const alertsKey = ["account", "alerts"] as const;
const aiKey = ["account", "ai"] as const;
const libraryKey = ["account", "library"] as const;
const adminKey = ["account", "admin"] as const;
const changesSession = new Set([
  "/auth/login",
  "/auth/logout",
  "/auth/logout-all",
  "/auth/reset",
  "/auth/verify",
  "/me/password",
  "/auth/google/callback",
]);

export function AccountProvider({ children }: { children: ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <AccountContextProvider>{children}</AccountContextProvider>
    </QueryClientProvider>
  );
}

function AccountContextProvider({ children }: { children: ReactNode }) {
  const cache = useQueryClient();
  const channel = useRef<BroadcastChannel | null>(null);
  const query = useQuery({
    queryKey: contextKey,
    queryFn: ({ signal }) => readAccountContext(signal),
  });
  const data = query.isError ? null : (query.data ?? null);
  const scope = data?.session_scope;

  useEffect(() => {
    cache.removeQueries({
      queryKey: sessionsKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: savedScreensKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: savedComparisonsKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: watchlistsKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: newsKey,
      predicate: ({ queryKey }) => queryKey[2] !== (scope ?? "guest"),
    });
    cache.removeQueries({
      queryKey: alertsKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: aiKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: libraryKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
    cache.removeQueries({
      queryKey: adminKey,
      predicate: ({ queryKey }) => queryKey[2] !== scope,
    });
  }, [cache, scope]);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const changes = new BroadcastChannel("finfetch-account");
    channel.current = changes;
    changes.addEventListener("message", async (event) => {
      if (event.data !== "session-changed") return;
      clearAiHandoff();
      await cache.cancelQueries({ queryKey: ["account"] });
      cache.removeQueries({ queryKey: sessionsKey });
      cache.removeQueries({ queryKey: savedScreensKey });
      cache.removeQueries({ queryKey: savedComparisonsKey });
      cache.removeQueries({ queryKey: watchlistsKey });
      cache.removeQueries({ queryKey: newsKey });
      cache.removeQueries({ queryKey: alertsKey });
      cache.removeQueries({ queryKey: aiKey });
      cache.removeQueries({ queryKey: libraryKey });
      cache.removeQueries({ queryKey: adminKey });
      await cache.resetQueries({ queryKey: contextKey });
    });
    return () => {
      channel.current = null;
      changes.close();
    };
  }, [cache]);

  async function refresh() {
    await query.refetch();
  }

  async function mutate<Path extends AccountWrite>(
    path: Path,
    body?: object,
    method: "POST" | "PATCH" | "DELETE" = "POST",
  ) {
    try {
      const result = await writeAccount(path, data?.csrf ?? "", body, method);
      if (changesSession.has(path) || (path === "/me" && method === "DELETE")) {
        clearAiHandoff();
        await cache.cancelQueries({ queryKey: ["account"] });
        cache.removeQueries({ queryKey: sessionsKey });
        cache.removeQueries({ queryKey: savedScreensKey });
        cache.removeQueries({ queryKey: savedComparisonsKey });
        cache.removeQueries({ queryKey: watchlistsKey });
        cache.removeQueries({ queryKey: newsKey });
        cache.removeQueries({ queryKey: alertsKey });
        cache.removeQueries({ queryKey: aiKey });
        cache.removeQueries({ queryKey: libraryKey });
        cache.removeQueries({ queryKey: adminKey });
        if (
          path === "/auth/logout" ||
          path === "/auth/logout-all" ||
          (path === "/me" && method === "DELETE")
        ) {
          cache.removeQueries({ queryKey: contextKey });
        }
        channel.current?.postMessage("session-changed");
      }
      return result;
    } catch (error) {
      if (error instanceof AccountError && error.code === "sign_in_required") {
        await cache.cancelQueries({ queryKey: ["account"] });
        cache.removeQueries({ queryKey: ["account"] });
        window.location.assign(
          signInFor(window.location.pathname) + "&notice=expired",
        );
      }
      throw error;
    }
  }

  return (
    <Context.Provider value={{ data, failed: query.isError, refresh, mutate }}>
      {children}
    </Context.Provider>
  );
}

export function useAccount(required: true): State;
export function useAccount(required?: false): State | null;
export function useAccount(required = false) {
  const value = useContext(Context);
  if (!value && required)
    throw new Error("Account actions require AccountProvider.");
  return value;
}

export function useAccountSessions() {
  const scope = useAccount(true).data?.session_scope;
  return useQuery({
    queryKey: [...sessionsKey, scope],
    queryFn: ({ signal }) => readAccountSessions(signal),
    enabled: Boolean(scope),
  });
}
