import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "QASPER benchmark · StudyMate",
  description:
    "How StudyMate's retrieval and answers score on QASPER, a public benchmark of expert-answered questions about 416 research papers.",
};

export default function BenchmarkLayout({ children }: { children: React.ReactNode }) {
  return children;
}
