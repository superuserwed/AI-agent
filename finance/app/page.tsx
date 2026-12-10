import { Hero } from "@/components/hero";
import { StudioHeader } from "@/components/studio-header";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "研序 · AI智能投研助手",
  description: "从市场资料到带来源的个股研究初稿。",
};

export default function HomePage() {
  return <main id="main-content" className="landing"><StudioHeader /><Hero /></main>;
}

