import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({}), useSearchParams: () => null }));

import { safeNext } from "@/components/auth/login-form";

describe("safeNext (redirecionamento após o login)", () => {
  it.each([
    "//evil.com",
    "/\\evil.com",
    "/\\\\evil.com",
    "/\t/evil.com",
    "/ /evil.com",
    "https://evil.com",
    "javascript:alert(1)",
    "evil.com",
    "",
  ])("bloqueia %j", (next) => {
    expect(safeNext(next)).toBe("/app");
  });

  it("aceita caminhos internos com busca e âncora", () => {
    expect(safeNext("/app/carteira?aba=planos#topo")).toBe("/app/carteira?aba=planos#topo");
    expect(safeNext("/admin")).toBe("/admin");
  });

  it("sem parâmetro vai para /app", () => {
    expect(safeNext(null)).toBe("/app");
  });
});
