"use client";
import { useRouter } from "next/navigation";
import { PackagesGrid } from "@/components/packages-grid";
import { Skeleton } from "@/components/ui/skeleton";
import { usePackages } from "@/hooks/use-credits";
import { FALLBACK_PACKAGES } from "@/lib/constants";

export function PublicPackages() {
  const { data, isLoading, isError } = usePackages();
  const router = useRouter();
  if (isLoading)
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-80" />
        ))}
      </div>
    );
  const pkgs = !isError && data?.length ? data : FALLBACK_PACKAGES;
  return <PackagesGrid packages={pkgs} actionLabel="Começar agora" onSelect={() => router.push("/cadastro")} />;
}
