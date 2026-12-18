import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Developer Platform · Release workspace",
  description: "Find your team's apps, review releases and follow deployments.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
