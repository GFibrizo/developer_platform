import LocalWorkspace from "@/components/local-workspace";
import Service from "@/components/service";
import { notFound } from "next/navigation";
export const dynamic = "force-dynamic";
export default async function Page({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  if (process.env.PLATFORM_MODE !== "local") notFound();
  const { name } = await params;
  return name === "orders-api" ? <LocalWorkspace /> : <Service name={name} />;
}
