import Workspace from "@/components/workspace";
import Home from "@/components/home";
import { redirect } from "next/navigation";
export const dynamic = "force-dynamic";
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ operation?: string }>;
}) {
  if (process.env.PLATFORM_MODE !== "local") return <Workspace />;
  const { operation } = await searchParams;
  if (operation)
    redirect("/apps/orders-api?operation=" + encodeURIComponent(operation));
  return <Home />;
}
