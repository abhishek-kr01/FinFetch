"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  accountRequest,
  AccountError,
  type AccountContext,
} from "@/lib/api/account";
import { signInFor } from "@/lib/account-navigation";

type State = {
  data: AccountContext | null;
  failed: boolean;
  refresh: () => Promise<void>;
  mutate: <T = void>(
    path: string,
    body?: object,
    method?: "POST" | "PATCH" | "DELETE",
  ) => Promise<T>;
};

const Context = createContext<State | null>(null);

export function AccountProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<AccountContext | null>(null);
  const [failed, setFailed] = useState(false);
  const inFlight = useRef<Promise<void> | null>(null);

  const refresh = useCallback(() => {
    if (inFlight.current) return inFlight.current;
    inFlight.current = accountRequest<AccountContext>("/auth/context")
      .then(
        (next) => {
          setData(next);
          setFailed(false);
        },
        () => {
          setData(null);
          setFailed(true);
        },
      )
      .finally(() => {
        inFlight.current = null;
      });
    return inFlight.current;
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  function mutate<T = void>(
    path: string,
    body?: object,
    method: "POST" | "PATCH" | "DELETE" = "POST",
  ) {
    return accountRequest<T>(path, { method, body, csrf: data?.csrf }).catch(
      (error: unknown) => {
        if (
          error instanceof AccountError &&
          error.code === "sign_in_required"
        ) {
          window.location.assign(
            signInFor(window.location.pathname) + "&notice=expired",
          );
        }
        throw error;
      },
    );
  }

  return (
    <Context.Provider value={{ data, failed, refresh, mutate }}>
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
