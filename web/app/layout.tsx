import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DevMind — Repository review",
  description: "Review evidence from a deterministic repository scan.",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
