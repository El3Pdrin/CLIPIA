"use client";
import * as React from "react";
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { AdminQueryState } from "@/components/admin/admin-ui";
import { toast } from "@/components/ui/toast";
import { useAdminPricing, useUpdatePricing, type AdminPricing, type ModelCost, type PackageCfg, type PlanCfg } from "@/hooks/use-admin";
import { NativeSelect } from "@/components/ui/select";
import { formatBRL } from "@/lib/format";
import { TOOL_LABELS, TOOL_ORDER } from "@/lib/constants";

type Pending = Parameters<ReturnType<typeof useUpdatePricing>["mutate"]>[0];

export default function AdminPricingPage() {
  const q = useAdminPricing();
  return (
    <div>
      <PageHeader
        title="Preços e planos"
        description="Valores aplicados pelo backend em novas cobranças. Pagamentos e assinaturas já criados mantêm o valor original."
      />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && <Editor key={q.data.updated_at ?? "default"} data={q.data} />}
    </div>
  );
}

function Editor({ data }: { data: AdminPricing }) {
  const update = useUpdatePricing();
  const [values, setValues] = React.useState<Record<string, string>>(() =>
    Object.fromEntries(data.values.map((v) => [v.key, String(v.value)])),
  );
  const [packages, setPackages] = React.useState<PackageCfg[]>(
    data.packages.map(({ id, name, credits, price_cents, active }) => ({ id, name, credits, price_cents, active: active ?? true })),
  );
  const [plans, setPlans] = React.useState<PlanCfg[]>(
    data.plans.map(({ id, name, monthly_credits, price_cents, annual_price_cents, active, recommended, features, pending, tools, legacy }) => ({
      id, name, monthly_credits, price_cents, annual_price_cents: annual_price_cents ?? null, active: active ?? true,
      recommended: !!recommended, features, pending: pending ?? [], tools: tools ?? [], legacy: !!legacy,
    })),
  );
  const [models, setModels] = React.useState<ModelCost[]>(data.model_costs ?? []);
  const [storyModel, setStoryModel] = React.useState<string>(data.story_cost_model ?? "");
  const [pending, setPending] = React.useState<Pending | null>(null);
  const [reason, setReason] = React.useState("");
  const groups = [...new Set(data.values.map((v) => v.group))];

  const changedValues = Object.fromEntries(
    data.values
      .filter((v) => values[v.key] !== "" && Number(values[v.key]) !== v.value)
      .map((v) => [v.key, Number(values[v.key])]),
  );

  const submit = (body: Omit<Pending, "reason">) => {
    setReason("");
    setPending(body as Pending);
  };

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Custos em créditos</CardTitle>
          <CardDescription>Quanto cada ação consome da carteira. Interações na comunidade e no bate-papo nunca consomem créditos.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {groups.map((g) => (
            <div key={g}>
              <p className="mb-3 text-xs font-medium uppercase tracking-wide text-fg-muted">{g}</p>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {data.values
                  .filter((v) => v.group === g)
                  .map((v) => (
                    <div key={v.key} className="space-y-1.5">
                      <Label htmlFor={v.key} className="flex items-center gap-2">
                        {v.label} {v.overridden && <Badge variant="info">alterado</Badge>}
                      </Label>
                      <div className="flex gap-2">
                        <Input
                          id={v.key}
                          type="number"
                          min={v.min}
                          max={v.max}
                          value={values[v.key]}
                          onChange={(e) => setValues({ ...values, [v.key]: e.target.value })}
                        />
                        {v.overridden && (
                          <Button
                            variant="ghost"
                            size="icon"
                            title={`Voltar ao padrão (${v.default})`}
                            aria-label={`Voltar ${v.label} ao padrão`}
                            onClick={() => submit({ values: { [v.key]: null } })}
                          >
                            <RotateCcw />
                          </Button>
                        )}
                      </div>
                      <p className="text-xs text-fg-muted">Padrão: {v.default}</p>
                    </div>
                  ))}
              </div>
            </div>
          ))}
          <Button disabled={!Object.keys(changedValues).length} onClick={() => submit({ values: changedValues })}>
            Salvar custos
          </Button>
        </CardContent>
      </Card>

      <ListEditor
        title="Pacotes adicionais"
        description="Compra única via Pix ou cartão, para assinantes. Créditos liberados somente após a confirmação do pagamento."
        overridden={data.packages_overridden}
        rows={packages}
        setRows={setPackages}
        creditsKey="credits"
        blank={{ id: "", name: "", credits: 100, price_cents: 1990 }}
        onSave={() => submit({ packages })}
        onReset={() => submit({ reset_packages: true })}
      />
      <ListEditor
        title="Planos de assinatura"
        description="Créditos mensais acumulativos enquanto a assinatura estiver ativa. Alterar o valor não muda assinaturas já ativas; marque no máximo um plano como recomendado."
        overridden={data.plans_overridden}
        rows={plans}
        setRows={setPlans}
        creditsKey="monthly_credits"
        blank={{ id: "", name: "", monthly_credits: 200, price_cents: 2990, annual_price_cents: null, active: true, recommended: false, features: [], pending: [], tools: [], legacy: false }}
        onSave={() => submit({ plans })}
        onReset={() => submit({ reset_plans: true })}
        withFeatures
      />

      <ModelCostsCard
        data={data}
        models={models}
        setModels={setModels}
        storyModel={storyModel}
        setStoryModel={setStoryModel}
        onSave={() => submit({ model_costs: models, story_cost_model: storyModel })}
      />

      <ConfirmDialog
        open={!!pending}
        onOpenChange={(v) => !v && setPending(null)}
        title="Aplicar alteração de preços?"
        description="A mudança vale imediatamente para novas cobranças e fica registrada na auditoria."
        confirmLabel="Aplicar"
        loading={update.isPending}
        onConfirm={() => {
          if (reason.trim().length < 5) return toast.error("Informe o motivo", "Mínimo de 5 caracteres.");
          update.mutate(
            { ...(pending as Pending), reason: reason.trim() },
            {
              onSuccess: () => {
                toast.success("Preços atualizados");
                setPending(null);
              },
              onError: (e) => toast.error("Não foi possível salvar", e.message),
            },
          );
        }}
      >
        <div className="space-y-1.5">
          <Label htmlFor="pricing-reason">Motivo (auditoria)</Label>
          <Input id="pricing-reason" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} placeholder="Reajuste trimestral" />
        </div>
      </ConfirmDialog>
    </div>
  );
}

function ListEditor<T extends PackageCfg | PlanCfg>({
  title, description, overridden, rows, setRows, creditsKey, blank, onSave, onReset, withFeatures,
}: {
  title: string;
  description: string;
  overridden: boolean;
  rows: T[];
  setRows: (r: T[]) => void;
  creditsKey: "credits" | "monthly_credits";
  blank: T;
  onSave: () => void;
  onReset: () => void;
  withFeatures?: boolean;
}) {
  const set = (i: number, patch: Partial<T>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const ids = rows.map((r) => r.id);
  const invalid = rows.some((r) => !/^[a-z0-9][a-z0-9_-]{1,31}$/.test(r.id) || r.name.trim().length < 2 || r.price_cents < 100 ||
    Number((r as unknown as Record<string, number>)[creditsKey]) < 1) || new Set(ids).size !== ids.length || !rows.length;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {title} {overridden && <Badge variant="info">alterado</Badge>}
        </CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {rows.map((r, i) => (
          <div key={i} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-[1fr_1.4fr_1fr_1fr_auto] sm:items-end">
            <Field label="ID" value={r.id} onChange={(v) => set(i, { id: v.toLowerCase() } as Partial<T>)} />
            <Field label="Nome" value={r.name} onChange={(v) => set(i, { name: v } as Partial<T>)} />
            <Field
              label={creditsKey === "credits" ? "Créditos" : "Créditos/mês"}
              type="number"
              value={String((r as unknown as Record<string, number>)[creditsKey])}
              onChange={(v) => set(i, { [creditsKey]: Number(v) } as Partial<T>)}
            />
            <Field
              label={`Preço (centavos) · ${formatBRL(r.price_cents || 0)}`}
              type="number"
              value={String(r.price_cents)}
              onChange={(v) => set(i, { price_cents: Number(v) } as Partial<T>)}
            />
            <Button variant="ghost" size="icon" aria-label="Remover item" disabled={rows.length === 1} onClick={() => setRows(rows.filter((_, j) => j !== i))}>
              <Trash2 />
            </Button>
            {withFeatures && "features" in r && (
              <div className="grid gap-2 sm:col-span-5 sm:grid-cols-2">
                <Field
                  label={`Preço anual (centavos) · ${r.annual_price_cents ? formatBRL(r.annual_price_cents) : "sem plano anual"}`}
                  type="number"
                  value={r.annual_price_cents ? String(r.annual_price_cents) : ""}
                  onChange={(v) => set(i, { annual_price_cents: v ? Number(v) : null } as unknown as Partial<T>)}
                />
                <div className="flex items-end gap-4 pb-2 text-sm">
                  <Check label="Recomendado" checked={!!r.recommended} onChange={(c) => set(i, { recommended: c } as unknown as Partial<T>)} />
                </div>
                <Field
                  label="Benefícios disponíveis (separados por ponto e vírgula)"
                  value={r.features.join("; ")}
                  onChange={(v) => set(i, { features: v.split(";").map((f) => f.trimStart()) } as unknown as Partial<T>)}
                />
                <Field
                  label="Benefícios pendentes / em breve (separados por ponto e vírgula)"
                  value={(r.pending ?? []).join("; ")}
                  onChange={(v) => set(i, { pending: v.split(";").map((f) => f.trimStart()) } as unknown as Partial<T>)}
                />
                <fieldset className="sm:col-span-2">
                  <legend className="mb-1 text-xs text-fg-muted">
                    Ferramentas liberadas (verificadas no backend quando &quot;Aplicar permissões por plano&quot; = 1)
                  </legend>
                  <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                    <Check label="Plano antigo: acesso total" checked={!!(r as PlanCfg).legacy}
                      onChange={(c) => set(i, { legacy: c } as unknown as Partial<T>)} />
                    {TOOL_ORDER.map((t) => {
                      const cur = (r as PlanCfg).tools ?? [];
                      return (
                        <Check key={t} label={TOOL_LABELS[t]} checked={!!(r as PlanCfg).legacy || cur.includes(t)}
                          onChange={(c) => set(i, { tools: c ? [...cur, t] : cur.filter((x) => x !== t) } as unknown as Partial<T>)} />
                      );
                    })}
                  </div>
                </fieldset>
              </div>
            )}
            <div className="sm:col-span-5">
              <Check label="Ativo (visível para novas compras)" checked={r.active ?? true} onChange={(c) => set(i, { active: c } as Partial<T>)} />
            </div>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => setRows([...rows, { ...blank }])}>
            <Plus /> Adicionar
          </Button>
          <Button size="sm" disabled={invalid} onClick={onSave}>Salvar {title.toLowerCase()}</Button>
          {overridden && (
            <Button variant="ghost" size="sm" onClick={onReset}>
              <RotateCcw /> Voltar ao padrão
            </Button>
          )}
        </div>
        {invalid && rows.length > 0 && (
          <p className="text-xs text-red-300">IDs únicos (letras minúsculas, números, - ou _), nome, créditos ≥ 1 e preço ≥ 100 centavos.</p>
        )}
      </CardContent>
    </Card>
  );
}

function Check({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className="size-4 accent-[#963FFF]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

const MODEL_NUM: { key: keyof ModelCost; label: string }[] = [
  { key: "image_cents", label: "Imagem (¢/un.)" },
  { key: "animation_second_cents", label: "Animação (¢/s)" },
  { key: "tts_minute_cents", label: "Narração (¢/min)" },
  { key: "render_minute_cents", label: "Renderização (¢/min)" },
  { key: "fixed_cents", label: "Fixo por geração (¢)" },
  { key: "input_mtok_cents", label: "LLM entrada (¢/1M tokens)" },
  { key: "output_mtok_cents", label: "LLM saída (¢/1M tokens)" },
  { key: "retry_factor", label: "Fator de tentativas (≥1)" },
];

function ModelCostsCard({
  data, models, setModels, storyModel, setStoryModel, onSave,
}: {
  data: AdminPricing;
  models: ModelCost[];
  setModels: (m: ModelCost[]) => void;
  storyModel: string;
  setStoryModel: (v: string) => void;
  onSave: () => void;
}) {
  const set = (i: number, patch: Partial<ModelCost>) => setModels(models.map((m, j) => (j === i ? { ...m, ...patch } : m)));
  const ids = models.map((m) => m.id);
  const invalid = models.some((m) => !/^[a-z0-9][a-z0-9_.-]{1,47}$/.test(m.id) || !m.provider.trim() || !m.model.trim() || m.retry_factor < 1)
    || new Set(ids).size !== ids.length || (!!storyModel && !ids.includes(storyModel));
  const margin = data.values.find((v) => v.key === "TARGET_MARGIN_PERCENT")?.value ?? 60;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Custos reais de provedores e margem</CardTitle>
        <CardDescription>
          Informe somente custos reais (centavos de real) dos contratos com os provedores. Sem custo cadastrado, o AI Video 3D usa a tabela fixa e
          a margem aparece como pendente. Fórmula: {data.margin_formula}. Margem alvo atual: {margin}%.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="rounded-xl border border-line p-3 text-sm">
          <p className="mb-2 font-medium">Receita efetiva por crédito</p>
          <ul className="grid gap-1 text-fg-muted sm:grid-cols-2 lg:grid-cols-3">
            {data.revenue_sources.map((r) => (
              <li key={r.label} className="flex justify-between gap-3">
                <span>{r.label}</span>
                <span className="text-fg">{r.cents_per_credit.toFixed(2).replace(".", ",")}¢</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-fg-muted">
            Base usada no cálculo (a menor, conservadora): <span className="text-fg">{data.revenue_per_credit_cents.toFixed(4).replace(".", ",")}¢</span> por crédito.
          </p>
        </div>
        {models.map((m, i) => (
          <div key={i} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-4">
            <Field label="ID" value={m.id} onChange={(v) => set(i, { id: v.toLowerCase() })} />
            <Field label="Provedor" value={m.provider} onChange={(v) => set(i, { provider: v })} />
            <Field label="Modelo" value={m.model} onChange={(v) => set(i, { model: v })} />
            <Field label="Rótulo" value={m.label} onChange={(v) => set(i, { label: v })} />
            {MODEL_NUM.map((f) => (
              <Field key={f.key} label={f.label} type="number" value={String(m[f.key])} onChange={(v) => set(i, { [f.key]: Number(v) } as Partial<ModelCost>)} />
            ))}
            <div className="flex items-end justify-between gap-2 sm:col-span-2">
              <Check label="Ativo" checked={m.active} onChange={(c) => set(i, { active: c })} />
              <Button variant="ghost" size="icon" aria-label="Remover modelo" onClick={() => setModels(models.filter((_, j) => j !== i))}>
                <Trash2 />
              </Button>
            </div>
          </div>
        ))}
        <div className="flex flex-wrap items-end gap-3">
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              setModels([...models, { id: "", provider: "", model: "", label: "", image_cents: 0, animation_second_cents: 0, tts_minute_cents: 0,
                render_minute_cents: 0, fixed_cents: 0, input_mtok_cents: 0, output_mtok_cents: 0, retry_factor: 1, active: true }])
            }
          >
            <Plus /> Adicionar modelo
          </Button>
          <label className="flex items-center gap-2 text-sm text-fg-muted">
            Modelo usado no Vídeo 3D
            <NativeSelect aria-label="Modelo usado no Vídeo 3D" className="h-8 w-auto text-sm" value={storyModel} onChange={(e) => setStoryModel(e.target.value)}>
              <option value="">Tabela fixa (custo não configurado)</option>
              {models.filter((m) => m.id).map((m) => (
                <option key={m.id} value={m.id}>{m.label || m.id}</option>
              ))}
            </NativeSelect>
          </label>
          <Button size="sm" disabled={invalid} onClick={onSave}>Salvar custos de provedores</Button>
        </div>
        {invalid && <p className="text-xs text-red-300">IDs únicos (minúsculas, números, ., - ou _), provedor, modelo e fator ≥ 1. O modelo do Vídeo 3D precisa estar na lista.</p>}
      </CardContent>
    </Card>
  );
}

function Field({ label, value, onChange, type = "text" }: { label: string; value: string; onChange: (v: string) => void; type?: string }) {
  const id = React.useId();
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs text-fg-muted">{label}</Label>
      <Input id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}
