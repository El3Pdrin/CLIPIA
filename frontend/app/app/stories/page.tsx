import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { StoryHistory } from "@/components/stories/story-history";
import { StoryWizard } from "@/components/stories/story-wizard";

export const metadata: Metadata = { title: "Criar Vídeo 3D" };

export default function StoriesPage() {
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader title="Criar Vídeo 3D" description="Descreva sua ideia, escolha a duração e o estilo. Você revisa o roteiro antes de gerar." />
      <StoryWizard />
      <StoryHistory />
    </div>
  );
}
