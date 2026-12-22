import type { Metadata } from "next";
import { Suspense } from "react";
import { OnboardingPage } from "@/components/onboarding/onboarding-page";

export const metadata: Metadata = { title: "Boas-vindas", robots: { index: false } };

export default function WelcomePage() {
  return (
    <Suspense>
      <OnboardingPage />
    </Suspense>
  );
}
