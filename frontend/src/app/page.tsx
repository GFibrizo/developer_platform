import Workspace from "@/components/workspace";
import Home from "@/components/home";
import { redirect } from "next/navigation";
export const dynamic = "force-dynamic";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ operation?: string }>;
}) {
  if (process.env.PLATFORM_MODE === "pilot") {
    return (
      <main className="mx-auto max-w-xl px-6 py-16">
        <h1 className="text-2xl font-semibold">Developer Platform</h1>
        <p className="mt-3">
          Pilot access is closed until company sign-in is configured.
        </p>
      </main>
    );
  }
  if (process.env.PLATFORM_MODE !== "local") return <Workspace />;
  const { operation } = await searchParams;
  if (operation)
    redirect("/apps/orders-api?operation=" + encodeURIComponent(operation));
  return <Home />;
}
