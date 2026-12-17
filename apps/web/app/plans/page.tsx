import type { Metadata } from "next";
import { PlanList } from "./PlanList";

export const metadata: Metadata = { title: "사업계획서" };

export default function PlansPage() {
  return <PlanList />;
}
