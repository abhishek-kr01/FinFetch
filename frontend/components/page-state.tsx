import type { ReactNode } from "react";

export function PageState({
  children,
  action,
  announcement,
}: {
  children: ReactNode;
  action?: ReactNode;
  announcement?: "status" | "alert";
}) {
  return (
    <div className="panel max-w-xl space-y-4 p-4 sm:p-6">
      <p className="secondary-text" role={announcement}>
        {children}
      </p>
      {action}
    </div>
  );
}
