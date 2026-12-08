import { StudioNav } from "@/components/youtube/studio-nav";

export default function YoutubeStudioLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl">
      <StudioNav />
      <div className="pt-6">{children}</div>
    </div>
  );
}
