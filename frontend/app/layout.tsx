import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistSans } from "geist/font/sans";
import { AccountProvider } from "@/components/account/provider";
import { initializeTheme } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinFetch",
  description: "FinFetch financial research workspace",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: initializeTheme }} />
      </head>
      <body className={GeistSans.className}>
        <AccountProvider>{children}</AccountProvider>
      </body>
    </html>
  );
}
